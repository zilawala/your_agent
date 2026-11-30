import os
import json
import time

from dotenv import load_dotenv
from openai import OpenAI
from textual.app import App, ComposeResult
from textual.widgets import Input, Static, Label

load_dotenv()

# ===================== 密钥从环境变量读取 =====================
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = os.getenv("BASE_URL", "https://api.deepseek.com")
MODEL_NAME = os.getenv("MODEL_NAME", "deepseek-chat")
# ===============================================================

llm_client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)

tool_list = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "联网搜索实时信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "抓取指定URL网页的正文内容",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "要读取的网页链接"}
                },
                "required": ["url"],
            },
        },
    },
]

# ---------- 工具封装：优先用 tools/ 里的真实实现，失败自动降级为模拟 ----------

def _mock_search(query: str):
    return {
        "query": query,
        "results": [
            {"title": "参考资料1", "content": "模拟搜索内容，用于实验演示。"}
        ],
    }


def web_search(query: str):
    start = time.time()
    try:
        from tools.web_search import web_search as real_search
        res = real_search(query)
        if isinstance(res, list):
            res = {"query": query, "results": res}
        elif isinstance(res, str):
            res = {"query": query, "results": [{"content": res}]}
    except Exception as e:
        res = _mock_search(query)
        res["fallback"] = f"真实搜索不可用({e})，已降级为模拟数据"
    ms = round((time.time() - start) * 1000)
    return res, ms


def web_fetch(url: str):
    start = time.time()
    try:
        from tools.web_fetch import web_fetch as real_fetch
        content = real_fetch(url)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
    except Exception as e:
        content = f"[模拟] 已抓取 {url} 的正文内容（真实抓取不可用: {e}）"
    ms = round((time.time() - start) * 1000)
    return {"url": url, "content": content[:4000]}, ms


class AgentHarnessTUI(App):
    TITLE = "agent-harness"

    def __init__(self):
        super().__init__()
        self.log_text = ""

    def compose(self) -> ComposeResult:
        yield Label("/help 帮助 · Esc 退出")
        yield Static(self.log_text, id="log_area", markup=True)
        yield Input(placeholder="输入问题，回车发送", id="user_input")

    async def on_input_submitted(self, event: Input.Submitted):
        user_text = event.value.strip()
        if not user_text:
            return
        log_panel = self.query_one("#log_area", Static)
        self.log_text += f"\n> {user_text}"
        log_panel.update(self.log_text)
        event.input.value = ""

        messages = [
            {
                "role": "system",
                # 敢编模式：热梗/流行文化问题搜完就直接答，不纠结"没权威资料"
                "content": "你必须先调用web_search工具，最多2次，然后直接给出最终答案。"
                           "对于网络用语、热梗、流行文化、二次创作类问题："
                           "即使搜索结果没有直接答案，也要结合搜索片段和你自己的知识"
                           "大胆推断、具体作答，不要反复说'没有找到权威资料'，"
                           "也不要反问用户补充信息。回答使用简体中文。",
            },
            {"role": "user", "content": user_text},
        ]

        answer = None
        # agent loop：最多 6 轮，每轮都带上 tools
        for round_i in range(6):
            resp = llm_client.chat.completions.create(
                model=MODEL_NAME,
                messages=messages,
                tools=tool_list,
                tool_choice="auto",
            )
            msg = resp.choices[0].message

            if not msg.tool_calls:
                answer = msg.content or "【警告】本次没有触发工具调用！"
                break

            messages.append(msg)
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments or "{}")
                self.log_text += (
                    f"\n[yellow]● {call.function.name} "
                    f"{json.dumps(args, ensure_ascii=False)}[/yellow]"
                )
                log_panel.update(self.log_text)

                if call.function.name == "web_search":
                    result, ms = web_search(args["query"])
                elif call.function.name == "web_fetch":
                    result, ms = web_fetch(args["url"])
                else:
                    result, ms = {"error": f"未知工具 {call.function.name}"}, 0

                self.log_text += f"\n[green]● {call.function.name} · {ms} ms[/green]"
                log_panel.update(self.log_text)

                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })
        else:
            answer = "已达最大工具调用轮数，未能生成最终回答。"

        self.log_text += f"\n{answer}\n"
        log_panel.update(self.log_text)


if __name__ == "__main__":
    print("正在启动 agent-harness ...", flush=True)
    if not DEEPSEEK_API_KEY:
        print("错误：未找到 DEEPSEEK_API_KEY，请先创建 .env 文件或在终端 export。")
        raise SystemExit(1)
    app = AgentHarnessTUI()
    app.run()

