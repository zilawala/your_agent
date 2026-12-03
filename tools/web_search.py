"""web_search：Serper(Google) 网页+视频主力 + 百度/Bing 免费兜底。"""
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                          "AppleWebKit/537.36 Chrome/120 Safari/537.36"}
BACKEND_TIMEOUT = 10
MAX_WAIT = 12


def _clean(text):
    return " ".join((text or "").split())


def _resolve_url(url):
    if url and "baidu.com/link" in url:
        try:
            return requests.head(url, headers=HEADERS, timeout=5,
                                 allow_redirects=True).url
        except Exception:
            return url
    return url


def _serper_headers():
    key = os.getenv("SERPER_API_KEY")
    if not key:
        raise RuntimeError("未配置 SERPER_API_KEY")
    return {"X-API-KEY": key, "Content-Type": "application/json"}


def _search_serper(query, max_results):
    """主力：Serper(Google) 网页搜索。"""
    resp = requests.post(
        "https://google.serper.dev/search",
        headers=_serper_headers(),
        json={"q": query, "num": max_results, "gl": "cn", "hl": "zh-cn"},
        timeout=BACKEND_TIMEOUT,
    )
    resp.raise_for_status()
    items = []
    for row in resp.json().get("organic", [])[:max_results]:
        items.append((_clean(row.get("title")), row.get("link", ""),
                      _clean(row.get("snippet"))))
    return items


def _search_baidu(query, max_results):
    """免费兜底：百度。"""
    resp = requests.get("https://www.baidu.com/s",
                        params={"wd": query, "rn": max_results},
                        headers=HEADERS, timeout=BACKEND_TIMEOUT)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    for node in soup.select("div.result, div.c-container")[:max_results]:
        link = node.select_one("h3 a")
        if not link:
            continue
        sn = node.select_one("div.c-abstract, span.content-right_8Zs40, div.c-span-last")
        items.append((_clean(link.get_text()), _resolve_url(link.get("href", "")),
                      _clean(sn.get_text()) if sn else ""))
    return items


def _search_bing(query, max_results):
    """免费兜底：Bing。"""
    resp = requests.get("https://www.bing.com/search",
                        params={"q": query, "count": max_results},
                        headers=HEADERS, timeout=BACKEND_TIMEOUT)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    for node in soup.select("li.b_algo")[:max_results]:
        link = node.select_one("h2 a")
        sn = node.select_one(".b_caption p, p")
        if not link:
            continue
        items.append((_clean(link.get_text()), link.get("href", ""),
                      _clean(sn.get_text()) if sn else ""))
    return items


BACKENDS = {"serper": _search_serper, "baidu": _search_baidu, "bing": _search_bing}


def _merge(results, max_results):
    seen, merged = set(), []
    lists = [(b, items) for b, items in results.items() if items]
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
    futures = {pool.submit(fn, query, max_results): name for name, fn in BACKENDS.items()}
    try:
        for fut in as_completed(futures, timeout=MAX_WAIT):
            name = futures[fut]
            pending.pop(name, None)
            try:
                results[name] = fut.result()
            except Exception as exc:
                errors[name] = str(exc)[:80]
            merged = _merge(results, max_results)
            if len(merged) >= max_results:
                break
    except Exception:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    for name in pending:
        errors[name] = "超时未返回"

    if not merged:
        merged = _merge(results, max_results)
    cost = round((time.time() - start) * 1000)
    if not merged:
        return f"未搜索到与「{query}」相关的结果。后端状态: {errors or '无响应'}"

    lines = [f"[融合搜索 | 总耗时 {cost} ms | 成功: {', '.join(results) or '无'} | "
             f"失败: {', '.join(errors) or '无'}]"]
    for i, (title, url, snippet, backend) in enumerate(merged, 1):
        lines.append(f"{i}. {title}\n   [{backend}] {url}\n   {snippet}")
    return "\n".join(lines)


def video_search(query: str, max_results: int = 5):
    """视频搜索：Serper Videos 端点直接返回 B站/YouTube 视频链接。"""
    start = time.time()
    items = []
    try:
        resp = requests.post(
            "https://google.serper.dev/videos",
            headers=_serper_headers(),
            json={"q": query, "num": max_results, "gl": "cn", "hl": "zh-cn"},
            timeout=BACKEND_TIMEOUT,
        )
        resp.raise_for_status()
        for row in resp.json().get("videos", [])[:max_results]:
            src = _clean(row.get("source"))
            items.append((_clean(row.get("title")), row.get("link", ""), src))
    except Exception:
        pass

    # 兜底：网页搜索 + 平台限定词
    if not items:
        for extra in ("bilibili", "youtube"):
            try:
                items = _search_serper(f"{query} {extra}", max_results)
                if items:
                    break
            except Exception:
                continue

    ms = round((time.time() - start) * 1000)
    if not items:
        return f"视频搜索「{query}」无直接结果。", ms
    lines = [f"[视频搜索 | {ms} ms | 命中 {len(items)} 条]"]
    for i, (title, url, src) in enumerate(items, 1):
        lines.append(f"{i}. {title}\n   视频链接: {url}\n   来源: {src}")
    return "\n".join(lines), ms


if __name__ == "__main__":
    print(web_search("黄仁勋世界巡演"))
    print()
    print(video_search("黄仁勋 世界巡演 AI")[0])
