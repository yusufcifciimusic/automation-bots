from dataclasses import dataclass
import hashlib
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

    return all_items
