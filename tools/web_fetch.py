"""web_fetch 工具：抓取网页并提取正文文本，带长度与异常防护。"""

import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
NOISE = ("script", "style", "noscript", "header", "footer", "nav", "aside")


def web_fetch(url: str, max_chars: int = 3000) -> str:
    """返回网页正文（纯文本），超长时截断。"""
    if not url.startswith(("http://", "https://")):
        return "[error] 仅支持 http/https 协议"

    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""

    for tag in soup(NOISE):
        tag.decompose()

    body = soup.find("article") or soup.find("main") or soup.body or soup
    text = "\n".join(
        line.strip() for line in body.get_text("\n").splitlines() if line.strip()
    )

    head = f"标题: {title}\n\n" if title else ""
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n…(正文过长，已截断至 {max_chars} 字符)"
    return head + text


if __name__ == "__main__":
    print(web_fetch("https://example.com"))
