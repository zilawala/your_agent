"""web_search 工具：多搜索后端并行融合（ddgs + bing），自动去重、超时控制、降级。"""
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}

BACKEND_TIMEOUT = 10   # 单个后端超时（秒）
MAX_WAIT = 12          # 等待所有后端的总上限（秒）

def _clean(text):
    """压缩连续空白，去掉首尾空格。"""
    return " ".join((text or "").split())

def _search_ddgs(query, max_results):
    """后端一：ddgs 库（原 duckduckgo_search）。"""
    from ddgs import DDGS
    items = []
    with DDGS(timeout=BACKEND_TIMEOUT) as ddgs:
        for row in ddgs.text(query, max_results=max_results):
            items.append((_clean(row["title"]), row["href"], _clean(row["body"])))
    return items

def _search_bing(query, max_results):
    """后端二：解析 Bing 搜索结果页（国内网络可用）。"""
    resp = requests.get(
        "https://www.bing.com/search",
        params={"q": query, "count": max_results},
        headers=HEADERS,
        timeout=BACKEND_TIMEOUT,
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    for node in soup.select("li.b_algo")[:max_results]:
        link = node.select_one("h2 a")
        snippet = node.select_one(".b_caption p, p")
        if not link:
            continue
        items.append((
            _clean(link.get_text()),
            link.get("href", ""),
            _clean(snippet.get_text()) if snippet else "",
        ))
    return items

# ---------- 后端注册表：新增后端只需写一个函数并在这里注册 ----------
BACKENDS = {
    "ddgs": _search_ddgs,
    "bing": _search_bing,
    # "tavily": _search_tavily,   # 以后接 Tavily/Bing API 在这里加一行
}

def _merge(results_by_backend, max_results):
    """融合多个后端结果：按 URL 去重，轮询交织排序保证来源多样性。"""
    seen = set()
    merged = []
    lists = [(b, items) for b, items in results_by_backend.items() if items]
    for depth in range(max_results):
        for b, items in lists:
            if depth < len(items):
                title, url, snippet = items[depth]
                key = url or title
                if key not in seen:
                    seen.add(key)
                    merged.append((title, url, snippet, b))
                if len(merged) >= max_results:
                    return merged
    return merged

def web_search(query: str, max_results: int = 5) -> str:
    """并行调用所有后端，融合去重后返回 标题/链接/摘要 文本。"""
    start = time.time()
    results, errors = {}, {}

    # 关键改进：所有后端并行执行，总耗时 ≈ 最慢的那个，而不是相加
    with ThreadPoolExecutor(max_workers=len(BACKENDS)) as pool:
        futures = {pool.submit(fn, query, max_results): name
                   for name, fn in BACKENDS.items()}
        try:
            for fut in as_completed(futures, timeout=MAX_WAIT):
                name = futures[fut]
                try:
                    results[name] = fut.result()
                except Exception as exc:
                    errors[name] = str(exc)
        except Exception:
            pass  # 总超时：用已返回的部分结果
        for fut in futures:
            fut.cancel()

    merged = _merge(results, max_results)
    cost = round((time.time() - start) * 1000)

    if not merged:
        return f"未搜索到与「{query}」相关的结果。后端状态: {errors or '无响应'}"

    lines = [
        f"[融合搜索 | 总耗时 {cost} ms | "
        f"成功: {', '.join(results) or '无'} | 失败: {', '.join(errors) or '无'}]"
    ]
    for i, (title, url, snippet, backend) in enumerate(merged, 1):
        lines.append(f"{i}. {title}\n   [{backend}] {url}\n   {snippet}")
    return "\n".join(lines)

# 单独运行本文件时可以直接测试：python tools/web_search.py
if __name__ == "__&#8203;main__":
    print(web_search("今天新闻"))
