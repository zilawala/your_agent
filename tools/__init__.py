from .web_search import web_search
from .web_fetch import web_fetch

TOOLS = {
    "web_search": (web_search, {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "搜索互联网，返回若干条结果的标题、链接与摘要",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"},
                    "max_results": {"type": "integer", "description": "返回条数，默认5"},
                },
                "required": ["query"],
            },
        },
    }),
    "web_fetch": (web_fetch, {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "抓取指定 URL 的网页正文文本",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "目标网址"},
                    "max_chars": {"type": "integer", "description": "正文最大字符数，默认3000"},
                },
                "required": ["url"],
            },
        },
    }),
}

TOOL_SCHEMAS = [schema for _, schema in TOOLS.values()]
