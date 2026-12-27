from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import feedparser
import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT = 15


@dataclass
class GigItem:
    id: str
    source: str
    title: str
    url: str
    budget: str = ""
    bid_info: str = ""
    summary: str = ""
    published_at: str = ""


def _make_id(source: str, url: str, title: str) -> str:
    raw = f"{source}:{url or title}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:24]


def fetch_freelancer(queries: list[str]) -> list[GigItem]:
    """Fetch active open-bid projects from Freelancer.com public API."""
    items: list[GigItem] = []
    seen_ids: set[int] = set()
    for q in queries:
        try:
            resp = requests.get(
                "https://www.freelancer.com/api/projects/0.1/projects/active/",
                params={"query": q, "limit": 20, "compact": "true"},
                headers=HEADERS,
                timeout=TIMEOUT,
            )
            resp.raise_for_status()
            for p in resp.json().get("result", {}).get("projects", []):
                pid = p.get("id")
                if not pid or pid in seen_ids:
                    continue
                seen_ids.add(pid)
                title = (p.get("title") or "").strip()
                seo = (p.get("seo_url") or "").strip()
                if not title or not seo:
                    continue
                url = f"https://www.freelancer.com/projects/{seo}"
                cur = (p.get("currency") or {}).get("code", "USD")
                bmin = (p.get("budget") or {}).get("minimum")
                bmax = (p.get("budget") or {}).get("maximum")
                budget = f"{bmin}-{bmax} {cur}" if bmin is not None and bmax is not None else ""
                bids = (p.get("bid_stats") or {}).get("bid_count")
                bid_info = f"{bids} teklif" if bids is not None else ""
                ts = p.get("time_submitted")
                pub = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if isinstance(ts, (int, float)) else ""
                items.append(
                    GigItem(
                        id=_make_id("Freelancer", str(pid), title),
                        source="Freelancer.com (Anlık)",
                        title=title,
                        url=url,
                        budget=budget,
                        bid_info=bid_info,
                        summary=(p.get("preview_description") or "")[:400],
                        published_at=pub,
                    )
                )
        except Exception as exc:
            print(f"[Freelancer:{q}] Hata: {exc}")
    return items


def fetch_itch_board(name: str, board_url: str) -> list[GigItem]:
    """Fetch paid indie game help-wanted topics from itch.io."""
    items: list[GigItem] = []
    seen: set[str] = set()
    try:
        resp = requests.get(board_url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.select("a.topic_title, .topic_row a"):
            href = (a.get("href") or "").strip()
            if "/t/" not in href:
                continue
            full_url = urljoin("https://itch.io", href)
            if full_url in seen:
                continue
            title = " ".join(a.get_text(" ", strip=True).split())
            if len(title) < 6:
                continue
            seen.add(full_url)
            items.append(
                GigItem(
                    id=_make_id("itch", full_url, title),
                    source=name,
                    title=title,
                    url=full_url,
                    budget="Paid (Indie)",
                )
            )
    except Exception as exc:
        print(f"[itch.io] Hata: {exc}")
    return items


def fetch_rss(name: str, feed_url: str) -> list[GigItem]:
    items: list[GigItem] = []
    try:
        resp = requests.get(feed_url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries[:35]:
            title = " ".join((entry.get("title") or "").split())
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            raw_sum = entry.get("summary") or entry.get("description") or ""
            clean_sum = BeautifulSoup(raw_sum, "html.parser").get_text(" ", strip=True)[:400]
            items.append(
                GigItem(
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


def collect_all_gigs(config: dict) -> list[GigItem]:
    src = config.get("sources", {})
    all_items: list[GigItem] = []
    if src.get("freelancer_queries"):
        all_items.extend(fetch_freelancer(src["freelancer_queries"]))
    for board in src.get("itch_boards", []):
        all_items.extend(fetch_itch_board(board["name"], board["url"]))
    for feed in src.get("rss_feeds", []):
        all_items.extend(fetch_rss(feed["name"], feed["url"]))
    return all_items
