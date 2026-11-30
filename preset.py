from tools.web_search import web_search
from tools.web_fetch import web_fetch

# ---------- 工具 schema：给模型看的"说明书" ----------

TOOL_DEF_SEARCH = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": "联网搜索实时信息、新闻、热点，当需要最新资讯时使用",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词"
                },
                "max_results": {
                    "type": "integer",
                    "description": "返回结果条数，默认 5"
                }
            },
            "required": ["query"]
        }
    }
}

TOOL_DEF_FETCH = {
    "type": "function",
    "function": {
        "name": "web_fetch",
        "description": "抓取指定 URL 的网页正文文本，用于阅读搜索结果中的某个链接",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "目标网址"
                }
            },
            "required": ["url"]
        }
    }
}

# ---------- 插件注册表：key、schema 里的 name、函数名三者保持一致 ----------

PLUGINS = {
    "web_search": {
        "func": web_search,
        "schema": TOOL_DEF_SEARCH
    },
    "web_fetch": {
        "func": web_fetch,
        "schema": TOOL_DEF_FETCH
    }
}

# ---------- 模型接口配置（改成你自己的值） ----------

API_KEY = "sk-xxxxxxxxxxxxxxxx"           # ← 填你的 key
BASE_URL = "https://api.openai.com/v1"    # ← OpenAI 兼容端点，写到 /v1 这级
MODEL = "gpt-4o-mini"                     # ← 按你的服务商改模型名
