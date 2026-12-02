from dataclasses import dataclass
import hashlib
import json
import re
from bs4 import BeautifulSoup
import feedparser
import requests

HEADERS = {
    "User-Agent": "yt-niche-research-bot/1.0 (+https://github.com/local/yt-niche-bot)"
}
TIMEOUT = 15


@dataclass
class TopicItem:
    """Normalized topic/trend item collected from any source."""
    id: str
    source: str
    title: str
    url: str
    summary: str = ""
    metric: str = ""
    raw_score: int = 0
    published_at: str = ""


def _make_id(source: str, url: str, title: str) -> str:
    key = f"{source}|{url or title}".encode("utf-8", errors="ignore")
    return hashlib.sha256(key).hexdigest()[:24]


def fetch_google_trends(geo: str, name: str) -> list[TopicItem]:
    """Fetch daily trending searches from Google Trends RSS."""
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    items: list[TopicItem] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        for entry in feed.entries[:20]:
            title = (entry.get("title") or "").strip()
            if not title:
                continue
            traffic = entry.get("ht_approx_traffic", "")
            link = entry.get("link") or f"https://trends.google.com/trends/explore?geo={geo}&q={requests.utils.quote(title)}"
            news_title = entry.get("ht_news_item_title", "")
            summary = f"{news_title}".strip()
            items.append(
                TopicItem(
                    id=_make_id(name, title, title),
                    source=name,
                    title=title,
                    url=link,
                    summary=summary,
                    metric=f"Trend Hacmi: {traffic}" if traffic else "Google Trend",
                    raw_score=3,
                    published_at=entry.get("published", ""),
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def fetch_reddit(subreddit: str, sort: str, limit: int, min_upvotes: int, name: str) -> list[TopicItem]:
    """Fetch hot/top posts from a public subreddit JSON endpoint."""
    url = f"https://www.reddit.com/r/{subreddit}/{sort}.json?limit={limit}"
    items: list[TopicItem] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        data = resp.json().get("data", {}).get("children", [])
        for child in data:
            post = child.get("data", {})
            if post.get("stickied") or post.get("over_18"):
                continue
            upvotes = int(post.get("ups", 0))
            if upvotes < min_upvotes:
                continue
            title = (post.get("title") or "").strip()
            permalink = post.get("permalink", "")
            post_url = f"https://www.reddit.com{permalink}" if permalink else (post.get("url") or "")
            selftext = (post.get("selftext") or "")[:400].strip()
            comments = int(post.get("num_comments", 0))
            items.append(
                TopicItem(
                    id=_make_id(name, post_url, title),
                    source=name,
                    title=title,
                    url=post_url,
                    summary=selftext,
                    metric=f"▲ {upvotes} | 💬 {comments}",
                    raw_score=2 if upvotes >= min_upvotes * 2 else 1,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def fetch_hacker_news(limit: int = 25, min_score: int = 80) -> list[TopicItem]:
    """Fetch top stories from Hacker News official Firebase API."""
    items: list[TopicItem] = []
    try:
        ids_resp = requests.get(
            "https://hacker-news.firebaseio.com/v0/topstories.json",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        ids_resp.raise_for_status()
        story_ids = ids_resp.json()[:limit]
        for sid in story_ids:
            try:
                s_resp = requests.get(
                    f"https://hacker-news.firebaseio.com/v0/item/{sid}.json",
                    headers=HEADERS,
                    timeout=8,
                )
                story = s_resp.json() or {}
                score = int(story.get("score", 0))
                if score < min_score:
                    continue
                title = (story.get("title") or "").strip()
                if not title:
                    continue
                url = story.get("url") or f"https://news.ycombinator.com/item?id={sid}"
                comments = int(story.get("descendants", 0))
                items.append(
                    TopicItem(
                        id=_make_id("Hacker News", url, title),
                        source="Hacker News",
                        title=title,
                        url=url,
                        metric=f"▲ {score} | 💬 {comments}",
                        raw_score=2 if score >= 200 else 1,
                    )
                )
            except Exception:
                continue
    except Exception as exc:
        print(f"[Kaynak Hatasi] Hacker News: {exc}")
    return items


def fetch_rss(name: str, url: str) -> list[TopicItem]:
    """Fetch entries from an RSS/Atom feed (e.g. Google News)."""
    items: list[TopicItem] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        for entry in feed.entries[:20]:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            summary = (entry.get("summary") or "")[:300].strip()
            items.append(
                TopicItem(
                    id=_make_id(name, link, title),
                    source=name,
                    title=title,
                    url=link,
                    summary=summary,
                    metric="RSS / Haber Trendi",
                    raw_score=1,
                    published_at=entry.get("published", ""),
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def fetch_x_trends(region_slug: str, name: str) -> list[TopicItem]:
    """Fetch current X (Twitter) trending topics via trends24.in."""
    url = f"https://trends24.in/{region_slug}/"
    items: list[TopicItem] = []
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")
        ol = soup.select_one("ol.trend-card__list")
        if not ol:
            return items
        for idx, a_tag in enumerate(ol.select("li a")[:20], start=1):
            title = a_tag.get_text(strip=True)
            if not title:
                continue
            search_url = f"https://x.com/search?q={requests.utils.quote(title)}"
            items.append(
                TopicItem(
                    id=_make_id(name, title, title),
                    source=name,
                    title=title,
                    url=search_url,
                    summary=f"X (Twitter) gundem siralamasi #{idx}",
                    metric=f"X Trend #{idx}",
                    raw_score=3 if idx <= 5 else 2,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def _parse_yt_count(text: str) -> int:
    """Parse YouTube counts like '1.2M views', '45K subscribers', '12,340 views'."""
    if not text:
        return 0
    cleaned = text.lower().replace(",", "").strip()
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kmb])?", cleaned)
    if not m:
        return 0
    val = float(m.group(1))
    mult = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(m.group(2) or "", 1)
    return int(val * mult)


def _fetch_channel_subs(channel_id: str) -> tuple[int, str]:
    """Fetch subscriber count for a YouTube channel without API key."""
    if not channel_id:
        return 0, ""
    url = f"https://www.youtube.com/channel/{channel_id}"
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=10,
        )
        m = re.search(r'"subscriberCountText":\{"simpleText":"([^"]+)"\}', resp.text)
        if m:
            sub_text = m.group(1)
            return _parse_yt_count(sub_text), sub_text
    except Exception:
        pass
    return 0, ""


def fetch_youtube_outliers(
    query: str,
    name: str,
    min_views: int = 25000,
    max_subs: int = 50000,
) -> list[TopicItem]:
    """Find YouTube outlier videos: high views on small/new channels without API key."""
    # sp=EgIIAw%3D%3D filters to 'This week'
    url = f"https://www.youtube.com/results?search_query={requests.utils.quote(query)}&sp=EgIIAw%253D%253D"
    items: list[TopicItem] = []
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        m = re.search(r"var ytInitialData = (\{.*?\});", resp.text)
        if not m:
            return items
        data = json.loads(m.group(1))
        sections = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        checked = 0
        for sec in sections:
            for item in sec.get("itemSectionRenderer", {}).get("contents", []):
                vr = item.get("videoRenderer")
                if not vr or checked >= 10:
                    continue
                vid = vr.get("videoId", "")
                title_runs = vr.get("title", {}).get("runs", [])
                title = title_runs[0].get("text", "").strip() if title_runs else ""
                view_text = vr.get("viewCountText", {}).get("simpleText", "")
                views = _parse_yt_count(view_text)
                if not vid or not title or views < min_views:
                    continue

                owner_runs = vr.get("ownerText", {}).get("runs", [])
                channel_name = owner_runs[0].get("text", "") if owner_runs else ""
                channel_id = (
                    owner_runs[0].get("navigationEndpoint", {})
                    .get("browseEndpoint", {})
                    .get("browseId", "")
                    if owner_runs
                    else ""
                )
                checked += 1
                subs, sub_text = _fetch_channel_subs(channel_id)
                if subs > max_subs and views < subs * 2:
                    continue

                ratio = round(views / max(subs, 1), 1) if subs else 0
                ratio_str = f"{ratio}x Outlier" if ratio else "Viral"
                metric = f"{view_text} | {sub_text or 'Yeni/Gizli Abone'} | {ratio_str}"
                items.append(
                    TopicItem(
                        id=_make_id("YouTube Outlier", vid, title),
                        source=f"YouTube Outlier ({name})",
                        title=f"{title} — [{channel_name}]",
                        url=f"https://www.youtube.com/watch?v={vid}",
                        summary=f"{view_text}, {sub_text}, {ratio_str}",
                        metric=metric,
                        raw_score=4 if ratio >= 5 else 2,
                    )
                )
    except Exception as exc:
        print(f"[Kaynak Hatasi] YouTube Outlier ({name}): {exc}")
    return items


def collect_all_topics(config: dict) -> list[TopicItem]:
    """Collect topics from all enabled sources in config.json."""
    sources_cfg = config.get("sources", {})
    all_items: list[TopicItem] = []

    for gt in sources_cfg.get("google_trends", []):
        if gt.get("enabled", True):
            all_items.extend(fetch_google_trends(gt["geo"], gt["name"]))

    for rd in sources_cfg.get("reddit", []):
        if rd.get("enabled", True):
            all_items.extend(
                fetch_reddit(
                    subreddit=rd["subreddit"],
                    sort=rd.get("sort", "hot"),
                    limit=int(rd.get("limit", 15)),
                    min_upvotes=int(rd.get("min_upvotes", 10)),
                    name=rd["name"],
                )
            )

    hn_cfg = sources_cfg.get("hacker_news", {})
    if hn_cfg.get("enabled", True):
        all_items.extend(
            fetch_hacker_news(
                limit=int(hn_cfg.get("limit", 25)),
                min_score=int(hn_cfg.get("min_score", 80)),
            )
        )

    for rss in sources_cfg.get("rss_feeds", []):
        if rss.get("enabled", True):
            all_items.extend(fetch_rss(rss["name"], rss["url"]))

    for xt in sources_cfg.get("x_trends", []):
        if xt.get("enabled", True):
            all_items.extend(fetch_x_trends(xt["region"], xt["name"]))

    for yt in sources_cfg.get("youtube_outliers", []):
        if yt.get("enabled", True):
            all_items.extend(
                fetch_youtube_outliers(
                    query=yt["query"],
                    name=yt["name"],
                    min_views=int(yt.get("min_views", 25000)),
                    max_subs=int(yt.get("max_subs", 50000)),
                )
            )

    return all_items
