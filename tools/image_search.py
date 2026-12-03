"""image_search：Serper(Google 图片) 主力 + Bing 兜底，返回真实图片直链。"""
import json
import re
import time

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
import os

load_dotenv()

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                          "AppleWebKit/537.36 Chrome/120 Safari/537.36"}
TIMEOUT = 10


def _fallback_get(url, params):
    try:
        return requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.SSLError:
        return requests.get(url, params=params, headers=HEADERS,
                            timeout=TIMEOUT, verify=False)


def _serper_images(query, max_results):
    key = os.getenv("SERPER_API_KEY")
    if not key:
        raise RuntimeError("未配置 SERPER_API_KEY")
    resp = requests.post(
        "https://google.serper.dev/images",
        headers={"X-API-KEY": key, "Content-Type": "application/json"},
        json={"q": query, "num": max_results, "gl": "cn", "hl": "zh-cn"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    items = []
    for row in resp.json().get("images", [])[:max_results]:
        url = row.get("imageUrl", "")
        if url:
            items.append({"title": row.get("title", ""), "url": url})
    return items


def _bing_images(query, max_results):
    params = {"q": query, "mkt": "zh-CN", "first": "1"}
    if "gif" in query.lower():
        params["qft"] = "+filterui:photo-animatedgif"
    resp = _fallback_get("https://www.bing.com/images/search", params)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    for a in soup.select("a.iusc"):
        try:
            d = json.loads(a.get("m", "{}"))
        except Exception:
            continue
        if d.get("murl"):
            items.append({"title": d.get("t", ""), "url": d["murl"]})
        if len(items) >= max_results:
            break
    return items


def _alive(url):
    try:
        r = requests.head(url, headers=HEADERS, timeout=5,
                          allow_redirects=True, verify=False)
        return r.status_code == 200 and r.headers.get("content-type", "").startswith("image")
    except Exception:
        return False


def image_search(query: str, max_results: int = 5):
    start = time.time()
    items = []
    # 先 Serper，失败或为空再 Bing
    try:
        items = _serper_images(query, max_results)
    except Exception:
        pass
    if not items:
        try:
            items = _bing_images(query, max_results)
        except Exception as e:
            return f"图片搜索失败: {e}", round((time.time() - start) * 1000)

    seen, lines, count = set(), [f"[图片搜索: {query}]"], 0
    for it in items:
        key = re.sub(r"[?#].*$", "", it["url"])
        if key in seen or not _alive(it["url"]):
            continue
        seen.add(key)
        count += 1
        lines.append(f"{count}. {' '.join(it['title'].split())[:50]}\n"
                     f"   图片直链: {it['url']}")
        if count >= max_results:
            break
    ms = round((time.time() - start) * 1000)
    if count == 0:
        return f"未找到「{query}」的可用图片。", ms
    lines.append(f"（存活 {count} 张，{ms} ms）")
    return "\n".join(lines), ms


if __name__ == "__main__":
    print(image_search("流泪猫猫头 gif")[0])
