from dataclasses import dataclass
import hashlib
from bs4 import BeautifulSoup
import feedparser
import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8",
}
TIMEOUT = 15


@dataclass
class TrBioJobItem:
    id: str
    source: str
    title: str
    url: str
    summary: str = ""
    published_at: str = ""


def _make_id(source: str, url: str, title: str) -> str:
    raw = f"{source}:{url or title}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:24]


def fetch_rss(name: str, feed_url: str) -> list[TrBioJobItem]:
    items: list[TrBioJobItem] = []
    try:
        resp = requests.get(feed_url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries[:40]:
            title = " ".join((entry.get("title") or "").split())
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            raw_sum = entry.get("summary") or entry.get("description") or ""
            clean_sum = BeautifulSoup(raw_sum, "html.parser").get_text(" ", strip=True)[:500]
            items.append(
                TrBioJobItem(
                    id=_make_id(name, link, title),
                    source=name,
                    title=title,
                    url=link,
                    summary=clean_sum,
                    published_at=entry.get("published") or "",
                )
            )
    except Exception as exc:
        print(f"[RSS:{name}] Hata: {exc}")
    return items


def collect_all_jobs(config: dict) -> list[TrBioJobItem]:
    all_items: list[TrBioJobItem] = []
    for feed in config.get("sources", {}).get("rss_feeds", []):
        all_items.extend(fetch_rss(feed["name"], feed["url"]))
    return all_items
