"""image_search 工具：用 Bing 图片搜索查找图片/GIF 的真实直链。"""
import json
import time

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                  "AppleWebKit/537.36 Chrome/120 Safari/537.36"
}
TIMEOUT = 10


def _get(url, params):
    """请求页面；某些环境缺 CA 证书时退回跳过验证。"""
    try:
        return requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.SSLError:
        return requests.get(url, params=params, headers=HEADERS,
                            timeout=TIMEOUT, verify=False)


def image_search(query: str, max_results: int = 5):
    """返回 (格式化文本, 耗时ms)，文本里含每张图片的真实直链。"""
    start = time.time()
    resp = _get("https://www.bing.com/images/search", {"q": query})
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")

    lines = [f"[图片搜索: {query}]"]
    count = 0
    for a in soup.select("a.iusc"):
        try:
            data = json.loads(a.get("m", "{}"))
        except Exception:
            continue
        murl = data.get("murl", "")
        if not murl:
            continue
        title = " ".join(data.get("t", "").split())[:60]
        count += 1
        lines.append(f"{count}. {title}\n   图片直链: {murl}")
        if count >= max_results:
            break

    ms = round((time.time() - start) * 1000)
    if count == 0:
        return f"未找到「{query}」的图片。", ms
    lines.append(f"（耗时 {ms} ms）")
    return "\n".join(lines), ms


if __name__ == "__&#8203;main__":
    print(image_search("奶蛙 闪身步 gif")[0])
