from dataclasses import dataclass
import hashlib
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import feedparser
import requests

try:
    from curl_cffi import requests as cf_requests
except ImportError:
    cf_requests = None

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT = 15


@dataclass
class MasterProgram:
    id: str
    source: str
    title: str
    url: str
    university: str = ""
    country: str = ""
    status_note: str = ""
    summary: str = ""
    published_at: str = ""


def _make_id(source: str, url: str, title: str) -> str:
    raw = f"{source}:{url or title}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:24]


def _http_get(url: str) -> requests.Response:
    if cf_requests is not None:
        try:
            resp = cf_requests.get(url, headers=HEADERS, impersonate="chrome", timeout=TIMEOUT)
            if resp.status_code < 400:
                return resp
        except Exception:
            pass
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp


def fetch_mastersportal(name: str, url: str) -> list[MasterProgram]:
    """Fetch Master's programs from Mastersportal search results."""
    items: list[MasterProgram] = []
    seen_urls: set[str] = set()
    try:
        resp = _http_get(url)
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "/studies/" not in href:
                continue
            full_url = urljoin("https://www.mastersportal.com", href).split("?")[0]
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            card = a.find_parent(["article", "div", "li"])
            card_txt = " ".join(card.get_text(" | ", strip=True).split()) if card else ""
            # Derive clean program title from URL slug if anchor text is generic
            slug = urlparse(full_url).path.rstrip("/").split("/")[-1].replace(".html", "")
            slug_title = slug.replace("-", " ").title()
            h_el = card.find(["h2", "h3", "h4"]) if card else None
            title = h_el.get_text(" ", strip=True) if h_el else slug_title
            if len(title) < 4 or "view programme" in title.lower():
                title = slug_title

            items.append(
                MasterProgram(
                    id=_make_id("Mastersportal", full_url, title),
                    source=name,
                    title=title,
                    url=full_url,
                    status_note="Başvuru / Program Sayfası",
                    summary=card_txt[:400],
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def fetch_erasmus_mundus() -> list[MasterProgram]:
    """Fetch Erasmus Mundus Joint Master programmes related to audio/sound/media."""
    url = "https://www.eacea.ec.europa.eu/scholarships/erasmus-mundus-catalogue_en"
    items: list[MasterProgram] = []
    try:
        resp = _http_get(url)
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            title = " ".join(a.get_text(" ", strip=True).split())
            if len(title) < 10:
                continue
            href = urljoin(url, a["href"].strip())
            items.append(
                MasterProgram(
                    id=_make_id("ErasmusMundus", href, title),
                    source="Erasmus Mundus Catalogue",
                    title=title,
                    url=href,
                    country="Avrupa (Erasmus Mundus)",
                    status_note="Burslu / Ortak Master",
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] Erasmus Mundus: {exc}")
    return items


def fetch_rss_programs(name: str, feed_url: str) -> list[MasterProgram]:
    """Fetch Master's program announcements and open calls from Google News / RSS."""
    items: list[MasterProgram] = []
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
                MasterProgram(
                    id=_make_id(name, link, title),
                    source=name,
                    title=title,
                    url=link,
                    summary=clean_sum,
                    published_at=entry.get("published") or "",
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def collect_all_programs(config: dict) -> list[MasterProgram]:
    src = config.get("sources", {})
    all_items: list[MasterProgram] = []

    for mp in src.get("mastersportal_queries", []):
        all_items.extend(fetch_mastersportal(mp["name"], mp["url"]))

    if src.get("erasmus_mundus", True):
        all_items.extend(fetch_erasmus_mundus())

    for feed in src.get("rss_feeds", []):
        all_items.extend(fetch_rss_programs(feed["name"], feed["url"]))

    return all_items
