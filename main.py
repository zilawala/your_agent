import os
import json
import time

from dotenv import load_dotenv
from openai import OpenAI
from textual.app import App, ComposeResult
from textual.widgets import Input, Static, Label

load_dotenv()

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = os.getenv("BASE_URL", "https://api.deepseek.com")
MODEL_NAME = os.getenv("MODEL_NAME", "deepseek-chat")

llm_client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)

SYSTEM_PROMPT = (
    "你是一个严谨的命令行 AI 助手，按以下规则工作：\n"
    "1. 判断问题类型：需要实时信息、具体数字、新闻、图片链接时才调用工具；"
    "闲聊、常识、逻辑、代码问题直接回答，不要调用工具。\n"
    "2. 需要网页信息用 web_search（最多2次）；要图片/GIF/表情包用 image_search；"
    "涉及价格、参数等精确数字时，用 web_fetch 抓取官方页面正文，以正文为准。\n"
    "3. 事实性回答必须基于搜索到的内容；搜索不到就明确说'公开信息未收录'，"
    "不要编造具体数字或链接。\n"
    "4. 网络热梗、流行文化类问题，结合搜索片段和自身知识大胆推断、具体作答。\n"
    "5. 引用了搜索结果的回答，末尾附【参考来源】列出标题和链接。\n"
    "6. 图片回答把 image_search 返回的直链完整输出，用 [标题](直链) 格式，一条不省略。\n"
    "7. 回答使用简体中文，先给结论，再给解释。\n"
    "8. 记住之前的对话内容，用户用代词（它/这个/那/上面说的）指代时，"
    "结合上文理解后再回答。"
)

tool_list = [
    {"type": "function", "function": {
        "name": "web_search", "description": "联网搜索网页信息，用于需要实时/最新信息的场景",
        "parameters": {"type": "object",
            "properties": {"query": {"type": "string", "description": "搜索关键词"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "image_search", "description": "搜索图片/GIF/表情包，返回真实图片直链",
        "parameters": {"type": "object",
            "properties": {"query": {"type": "string", "description": "图片搜索关键词"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "web_fetch", "description": "抓取指定URL网页的正文内容",
        "parameters": {"type": "object",
            "properties": {"url": {"type": "string", "description": "要读取的网页链接"}},
            "required": ["url"]}}},
]


def _mock_search(query):
    return {"query": query,
            "results": [{"title": "参考资料1", "content": "模拟搜索内容，用于实验演示。"}]}


def web_search(query: str):
    start = time.time()
    try:
        from tools.web_search import web_search as real
        res = real(query)
        if isinstance(res, list):
            res = {"query": query, "results": res}
        elif isinstance(res, str):
            res = {"query": query, "results": [{"content": res}]}
    except Exception as e:
        res = _mock_search(query)
        res["fallback"] = f"真实搜索不可用({e})，已降级为模拟数据"
    return res, round((time.time() - start) * 1000)


def image_search(query: str):
    start = time.time()
    try:
        from tools.image_search import image_search as real
        text, _ = real(query)
    except Exception as e:
        text = f"[图片搜索] 工具不可用: {e}"
    return {"query": query, "images": text}, round((time.time() - start) * 1000)


def web_fetch(url: str):
    start = time.time()
    try:
        from tools.web_fetch import web_fetch as real
        content = real(url)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
    except Exception as e:
        content = f"[模拟] 已抓取 {url} 的正文内容（真实抓取不可用: {e}）"
    return {"url": url, "content": content[:4000]}, round((time.time() - start) * 1000)


class AgentHarnessTUI(App):
    TITLE = "agent-harness"

    def __init__(self):
        super().__init__()
        self.log_text = ""
        self.history = []  # 跨轮次对话历史（只存最终问答，不存工具中间消息）

    def compose(self) -> ComposeResult:
        yield Label("/help 帮助 · /clear 清空对话 · Esc 退出")
        yield Static(self.log_text, id="log_area", markup=True)
        yield Input(placeholder="输入问题，回车发送", id="user_input")

    async def on_input_submitted(self, event: Input.Submitted):
        user_text = event.value.strip()
        if not user_text:
            return
        panel = self.query_one("#log_area", Static)
        event.input.value = ""

        if user_text == "/clear":
            self.history = []
            self.log_text = "（对话已清空）\n"
            panel.update(self.log_text)
            return

        self.log_text += f"\n> {user_text}"
        panel.update(self.log_text)

        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    *self.history[-24:],
                    {"role": "user", "content": user_text}]

        answer = None
        for round_i in range(6):
            resp = llm_client.chat.completions.create(
                model=MODEL_NAME,
                messages=messages,
                tools=tool_list,
                tool_choice="auto",   # 模型自主决定是否调用工具
                temperature=0.3,      # 低温：减少胡编，回答更稳定
            )
            msg = resp.choices[0].message

            if not msg.tool_calls:
                answer = msg.content or ""
                break

            messages.append(msg)
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments or "{}")
                self.log_text += (
                    f"\n[yellow]● {call.function.name} "
                    f"{json.dumps(args, ensure_ascii=False)}[/yellow]")
                panel.update(self.log_text)

                if call.function.name == "web_search":
                    result, ms = web_search(args["query"])
                elif call.function.name == "image_search":
                    result, ms = image_search(args["query"])
                elif call.function.name == "web_fetch":
                    result, ms = web_fetch(args["url"])
                else:
                    result, ms = {"error": f"未知工具 {call.function.name}"}, 0

                self.log_text += f"\n[green]● {call.function.name} · {ms} ms[/green]"
                panel.update(self.log_text)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(result, ensure_ascii=False)})
        else:
            answer = "已达最大工具调用轮数，未能生成最终回答。"

        if not answer:
            answer = "（本次未获得回答，请重试）"
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": answer})
        self.log_text += f"\n{answer}\n"
        panel.update(self.log_text)


if __name__ == "__main__":
    print("正在启动 agent-harness ...", flush=True)
    if not DEEPSEEK_API_KEY:
        print("错误：未找到 DEEPSEEK_API_KEY，请先创建 .env 文件或在终端 export。")
        raise SystemExit(1)
    AgentHarnessTUI().run()
