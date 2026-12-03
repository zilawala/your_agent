import os
import json
import time
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv
from openai import OpenAI
from textual.app import App, ComposeResult
from textual.widgets import Input, Static, Label

load_dotenv()

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = os.getenv("BASE_URL", "https://api.deepseek.com")
MODEL_NAME = os.getenv("MODEL_NAME", "deepseek-chat")

llm_client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)

# ============ 日志：messages + trace 全部落盘 ============
os.makedirs("logs", exist_ok=True)
LOG_FILE = os.path.join("logs", "agent.log")
logger = logging.getLogger("agent")
logger.setLevel(logging.DEBUG)
logger.handlers.clear()
_fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
_fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(_fh)
logger.propagate = False


def _j(obj, limit=1500):
    """把对象转成单行 JSON，过长截断。"""
    try:
        s = json.dumps(obj, ensure_ascii=False)
    except Exception:
        s = str(obj)
    return s if len(s) <= limit else s[:limit] + "...(截断)"


def log_messages(round_i, messages):
    """记录这一轮发给模型的完整 messages。"""
    logger.debug(f"=== MESSAGES round={round_i} count={len(messages)} ===")
    for i, m in enumerate(messages):
        logger.debug(f"  msg[{i}] role={m.get('role')} "
                     f"content={_j(m.get('content'), 800)}")
        if m.get("tool_calls"):
            logger.debug(f"           tool_calls={_j(m['tool_calls'], 1200)}")

# ========================================================

MAX_TOOL_ROUNDS = 6
HISTORY_TURNS = 30

SYSTEM_PROMPT = (
    "你是严谨且无所不搜的命令行 AI 助手。事实性问题先搜索再回答，绝不说'不知道'。\n"
    "1. 事实、新闻、冷门词、热梗——用 web_search；要视频链接用 video_search；"
    "图片/GIF/表情包用 image_search；精确数字用 web_fetch；"
    "纯逻辑、代码、翻译直接答，不要调工具。\n"
    "2. 关键词要一次搜准：通常 1-3 次搜索即可作答，总搜索不超过 5 次。\n"
    "3. 搜到新闻报道也算数：告诉用户是什么、谁发布的，附上报道或视频链接，"
    "不准因为没搜到原视频就说'这个视频不存在'。\n"
    "4. 必须给出明确结论，引用了搜索结果就末尾附【参考来源】列标题和链接。\n"
    "5. 图片回答把直链用 [标题](直链) 全部列出，一条不漏。\n"
    "6. 记住之前的对话，用户用'它/那个'指代时结合上下文理解。\n"
    "7. 简体中文，先结论后解释。"
)

tool_list = [
    {"type": "function", "function": {
        "name": "web_search", "description": "联网搜索网页，用于实时信息、新闻、事实、冷门词、热梗",
        "parameters": {"type": "object",
            "properties": {"query": {"type": "string", "description": "搜索关键词"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "video_search", "description": "搜索视频，直接返回B站/YouTube等视频链接，用户要视频链接时必须用它",
        "parameters": {"type": "object",
            "properties": {"query": {"type": "string", "description": "视频搜索关键词"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "image_search", "description": "搜索图片/GIF/表情包，返回真实图片直链",
        "parameters": {"type": "object",
            "properties": {"query": {"type": "string", "description": "图片搜索关键词"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "web_fetch", "description": "抓取指定URL网页正文，用于获取精确数据",
        "parameters": {"type": "object",
            "properties": {"url": {"type": "string", "description": "网页链接"}},
            "required": ["url"]}}},
]


def web_search(query: str):
    try:
        from tools.web_search import web_search as real
        return {"query": query, "results": real(query)}, 0
    except Exception as e:
        return {"error": str(e)}, 0


def video_search(query: str):
    try:
        from tools.web_search import video_search as real
        text, _ = real(query)
        return {"query": query, "videos": text}, 0
    except Exception as e:
        return {"error": str(e)}, 0


def image_search(query: str):
    try:
        from tools.image_search import image_search as real
        text, ms = real(query)
        return {"query": query, "images": text}, ms
    except Exception as e:
        return {"error": str(e)}, 0


def web_fetch(url: str):
    try:
        from tools.web_fetch import web_fetch as real
        content = real(url)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        return {"url": url, "content": content[:5000]}, 0
    except Exception as e:
        return {"url": url, "error": str(e)}, 0


def _chat_stream(messages, on_content=None, use_tools=True, round_i=0):
    """流式调用 DeepSeek，逐字回调 on_content；返回 (回答文本, 工具调用列表)。"""
    try:
        kwargs = dict(model=MODEL_NAME, messages=messages,
                      temperature=0.3, stream=True)
        if use_tools:
            kwargs.update(tools=tool_list, tool_choice="auto")
        stream = llm_client.chat.completions.create(**kwargs)
        content = ""
        tc_acc = {}
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta and delta.content:
                content += delta.content
                if on_content and not tc_acc:
                    on_content(content)
            if delta and delta.tool_calls:
                for t in delta.tool_calls:
                    i = t.index
                    acc = tc_acc.setdefault(i, {"id": "", "name": "", "arguments": ""})
                    if t.id:
                        acc["id"] = t.id
                    if t.function:
                        if t.function.name:
                            acc["name"] += t.function.name
                        if t.function.arguments:
                            acc["arguments"] += t.function.arguments
        tool_calls = [{"id": a["id"], "type": "function",
                       "function": {"name": a["name"], "arguments": a["arguments"]}}
                      for a in tc_acc.values() if a["name"]]
        result = (content, tool_calls)
    except Exception as e:
        logger.warning(f"流式失败，降级非流式: {e}")
        kwargs = dict(model=MODEL_NAME, messages=messages, temperature=0.3)
        if use_tools:
            kwargs.update(tools=tool_list, tool_choice="auto")
        resp = llm_client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        tool_calls = [{"id": t.id, "type": "function",
                       "function": {"name": t.function.name,
                                    "arguments": t.function.arguments}}
                      for t in (msg.tool_calls or [])]
        result = (msg.content or "", tool_calls)

    # 记录模型这一轮的响应
    logger.debug(f"=== RESPONSE round={round_i} "
                 f"content={_j(result[0], 1500)} "
                 f"tool_calls={_j(result[1], 1500)} ===")
    return result


def _run_round_tools(calls):
    """一轮内的多个工具调用并行执行。"""
    def one(call):
        name = call["function"]["name"]
        try:
            args = json.loads(call["function"].get("arguments") or "{}")
        except Exception:
            args = {}
        if name == "web_search":
            res, _ = web_search(args.get("query", ""))
        elif name == "video_search":
            res, _ = video_search(args.get("query", ""))
        elif name == "image_search":
            res, _ = image_search(args.get("query", ""))
        elif name == "web_fetch":
            res, _ = web_fetch(args.get("url", ""))
        else:
            res = {"error": f"未知工具 {name}"}
        log = (f"\n[yellow]● {name} "
               f"{json.dumps(args, ensure_ascii=False)}[/yellow]")
        return call, log, json.dumps(res, ensure_ascii=False)
    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(one, calls))


class AgentHarnessTUI(App):
    TITLE = "agent-harness"

    def __init__(self):
        super().__init__()
        self.log_text = ""
        self.history = []

    def compose(self) -> ComposeResult:
        yield Label(f"/help · /clear 清空对话 · Esc 退出 · trace → {LOG_FILE}")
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

        logger.info(f"========== USER> {user_text} ==========")
        self.log_text += f"\n> {user_text}"
        panel.update(self.log_text + "\n[yellow]⏳ 思考中…[/yellow]")

        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    *self.history[-HISTORY_TURNS:],
                    {"role": "user", "content": user_text}]

        t0 = time.time()
        answer = None

        for round_i in range(1, MAX_TOOL_ROUNDS + 1):
            log_messages(round_i, messages)  # 记录发给模型的 messages

            def call_llm():
                def on_partial(text):
                    self.call_from_thread(panel.update,
                                          self.log_text + f"\n{text}")
                return _chat_stream(messages, on_partial, True, round_i)
            content, tool_calls = await asyncio.to_thread(call_llm)

            if not tool_calls:
                answer = content or ""
                break

            messages.append({"role": "assistant", "content": content or "",
                             "tool_calls": tool_calls})
            if content.strip():
                self.log_text += f"\n[dim]💭 推理: {content.strip()}[/dim]"

            results = await asyncio.to_thread(_run_round_tools, tool_calls)
            for call, log, payload in results:
                self.log_text += log
                logger.info(
                    f"TRACE round={round_i} "
                    f"tool={call['function']['name']} "
                    f"args={call['function'].get('arguments')} "
                    f"result={_j(payload, 1200)}")
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": payload})

            self.log_text += (f"\n[cyan]第{round_i}轮完成 · "
                              f"已用 {round(time.time() - t0)}s[/cyan]")
            panel.update(self.log_text + "\n[yellow]⏳ 继续思考…[/yellow]")
        else:
            def final_call():
                def on_partial(text):
                    self.call_from_thread(panel.update,
                                          self.log_text + f"\n{text}")
                return _chat_stream(messages + [
                    {"role": "user",
                     "content": "请立即基于以上搜集到的所有信息给出明确最终答案，"
                                "不要再调用工具，也不要说资料不足。"}],
                    on_partial, use_tools=False, round_i=MAX_TOOL_ROUNDS + 1)
            answer, _ = await asyncio.to_thread(final_call)

        if not answer:
            answer = "（本次未获得回答，请重试）"
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": answer})
        total = round((time.time() - t0) * 1000)
        logger.info(f"ANSWER ({total} ms): {_j(answer, 3000)}")
        self.log_text += f"\n{answer}\n\n[green]✔ 完成 · 总耗时 {total} ms[/green]"
        panel.update(self.log_text)


if __name__ == "__main__":
    print(f"正在启动 agent-harness ...  日志: {os.path.abspath(LOG_FILE)}", flush=True)
    logger.info("========== 程序启动 ==========")
    if not DEEPSEEK_API_KEY:
        print("错误：未找到 DEEPSEEK_API_KEY，请检查 .env")
        raise SystemExit(1)
    AgentHarnessTUI().run()
