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
    "你能使用三个工具：web_search（网页搜索）、image_search（图片/GIF搜索）、"
    "web_fetch（抓网页正文）。"
    "当用户要图片、GIF、表情包、头像或任何图片链接时，"
    "必须调用image_search工具，并把返回的图片直链原样完整输出，"
    "一条都不能省略，用 Markdown 的 [标题](直链) 格式列出。"
    "其他问题先用web_search（最多2次），涉及具体数字时用web_fetch抓官方页面。"
    "最终答案必须给出明确结论（可以是估算）并注明依据，"
    "回答末尾附【参考来源】列出用到的链接。"
    "对热梗类问题结合搜索片段与自身知识大胆推断、具体作答。"
    "回答使用简体中文。"
)

tool_list = [
    {"type": "function", "function": {
        "name": "web_search", "description": "联网搜索网页信息",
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
        self.history = []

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
                model=MODEL_NAME, messages=messages, tools=tool_list, tool_choice="auto")
            msg = resp.choices[0].message

            if not msg.tool_calls:
                answer = msg.content or "【警告】本次没有触发工具调用！"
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
