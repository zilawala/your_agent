"""web_search 工具：多搜索后端并行融合，结果凑够即提前返回，卡死后端不影响总耗时。"""
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}

BACKEND_TIMEOUT = 10   # 单个后端超时（秒）
MAX_WAIT = 12          # 最长等待（秒），超过则用已有结果返回

def _clean(text):
    return " ".join((text or "").split())

def _search_ddgs(query, max_results):
    """后端一：ddgs 库（原 duckduckgo_search），境外社区内容。"""
    from ddgs import DDGS
    items = []
    with DDGS(timeout=BACKEND_TIMEOUT) as ddgs:
        for row in ddgs.text(query, max_results=max_results):
            items.append((_clean(row["title"]), row["href"], _clean(row["body"])))
    return items

def _search_bing(query, max_results):
    """后端二：解析 Bing 搜索结果页。"""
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

def _search_baidu(query, max_results):
    """后端三：百度搜索结果页（国内热梗/社区内容覆盖好）。"""
    resp = requests.get(
        "https://www.baidu.com/s",
        params={"wd": query, "rn": max_results},
        headers={**HEADERS, "Accept-Language": "zh-CN,zh;q=0.9"},
        timeout=BACKEND_TIMEOUT,
    )
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    for node in soup.select("div.result, div.c-container")[:max_results]:
        link = node.select_one("h3 a")
        if not link:
            continue
        snippet = node.select_one("div.c-abstract, span.content-right_8Zs40, div.c-span-last")
        items.append((
            _clean(link.get_text()),
            link.get("href", ""),
            _clean(snippet.get_text()) if snippet else "",
        ))
    return items

# 后端注册表：新增后端只需写一个函数 + 在这里加一行
BACKENDS = {
    "ddgs": _search_ddgs,
    "bing": _search_bing,
    "baidu": _search_baidu,
}

def _merge(results_by_backend, max_results):
    """按 URL 去重，轮询交织排序保证来源多样性。"""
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
    start = time.time()
    results, errors = {}, {}
    pending = dict(BACKENDS)
    merged = []

    pool = ThreadPoolExecutor(max_workers=len(BACKENDS))
    futures = {pool.submit(fn, query, max_results): name
               for name, fn in BACKENDS.items()}
    try:
        for fut in as_completed(futures, timeout=MAX_WAIT):
            name = futures[fut]
            pending.pop(name, None)
            try:
                results[name] = fut.result()
            except Exception as exc:
                errors[name] = str(exc)[:80]
            # 提前返回：已有后端的结果够数就不再等慢的那个
            merged = _merge(results, max_results)
            if len(merged) >= max_results:
                break
    except Exception:
        pass  # 总超时：用已返回的部分结果
    pool.shutdown(wait=False, cancel_futures=True)
    for name in pending:
        errors[name] = "超时未返回"

    if not merged:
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

if __name__ == "__main__":
    print(web_search("今天新闻"))
    import os
    os._exit(0)
