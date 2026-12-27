from datetime import datetime
import hashlib
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import feedparser
import requests

try:
    from curl_cffi import requests as cf_requests
except ImportError:
    cf_requests = None

from filters import BioJobItem

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT = 15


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


def fetch_arbeitnow() -> list[BioJobItem]:
    """Fetch Germany & Europe jobs from Arbeitnow public JSON API."""
    jobs: list[BioJobItem] = []
    try:
        resp = requests.get("https://www.arbeitnow.com/api/job-board-api", headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        for item in resp.json().get("data", []):
            title = item.get("title") or ""
            url = item.get("url") or ""
            if not title or not url:
                continue
            tags = " ".join(item.get("tags") or [])
            loc = item.get("location") or ("Remote" if item.get("remote") else "Germany/EU")
            if item.get("remote") and "remote" not in loc.lower():
                loc = f"{loc} (Remote)"
            pub = item.get("created_at")
            pub_str = datetime.fromtimestamp(pub).isoformat() if isinstance(pub, (int, float)) else str(pub or "")
            jobs.append(
                BioJobItem(
                    id=_make_id("Arbeitnow", url, title),
                    source="Arbeitnow (DE/EU)",
                    title=title,
                    company=item.get("company_name") or "Bilinmiyor",
                    location=loc,
                    url=url,
                    description=f"{tags} {BeautifulSoup(item.get('description', ''), 'html.parser').get_text(' ')[:1200]}",
                    published_at=pub_str,
                )
            )
    except Exception as exc:
        print(f"[Arbeitnow] Hata: {exc}")
    return jobs


def fetch_remotive() -> list[BioJobItem]:
    jobs: list[BioJobItem] = []
    try:
        resp = requests.get("https://remotive.com/api/remote-jobs?limit=100", headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        for item in resp.json().get("jobs", []):
            title = item.get("title") or ""
            url = item.get("url") or ""
            if not title or not url:
                continue
            jobs.append(
                BioJobItem(
                    id=_make_id("Remotive", url, title),
                    source="Remotive",
                    title=title,
                    company=item.get("company_name") or "Bilinmiyor",
                    location=item.get("candidate_required_location") or "Remote",
                    url=url,
                    description=f"{item.get('category', '')} {item.get('job_type', '')}",
                    published_at=item.get("publication_date") or "",
                )
            )
    except Exception as exc:
        print(f"[Remotive] Hata: {exc}")
    return jobs


def fetch_himalayas() -> list[BioJobItem]:
    jobs: list[BioJobItem] = []
    try:
        resp = requests.get("https://himalayas.app/jobs/api?limit=50", headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        for item in resp.json().get("jobs", []):
            title = item.get("title") or ""
            url = item.get("applicationLink") or item.get("guid") or ""
            if not title or not url:
                continue
            locs = item.get("locationRestrictions") or []
            loc_str = ", ".join(locs) if isinstance(locs, list) and locs else "Remote"
            pub = item.get("pubDate")
            pub_str = datetime.fromtimestamp(pub).isoformat() if isinstance(pub, (int, float)) else str(pub or "")
            jobs.append(
                BioJobItem(
                    id=_make_id("Himalayas", url, title),
                    source="Himalayas",
                    title=title,
                    company=item.get("companyName") or "Bilinmiyor",
                    location=loc_str,
                    url=url,
                    description=f"{item.get('excerpt', '')} {' '.join(item.get('categories') or [])}",
                    published_at=pub_str,
                )
            )
    except Exception as exc:
        print(f"[Himalayas] Hata: {exc}")
    return jobs


def fetch_jobicy() -> list[BioJobItem]:
    jobs: list[BioJobItem] = []
    try:
        resp = requests.get("https://jobicy.com/api/v2/remote-jobs?count=50", headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        for item in resp.json().get("jobs", []):
            title = item.get("jobTitle") or ""
            url = item.get("url") or ""
            if not title or not url:
                continue
            jobs.append(
                BioJobItem(
                    id=_make_id("Jobicy", url, title),
                    source="Jobicy",
                    title=title,
                    company=item.get("companyName") or "Bilinmiyor",
                    location=item.get("jobGeo") or "Remote",
                    url=url,
                    description=f"{item.get('jobIndustry', '')} {item.get('jobExcerpt', '')}",
                    published_at=str(item.get("pubDate") or ""),
                )
            )
    except Exception as exc:
        print(f"[Jobicy] Hata: {exc}")
    return jobs


def fetch_eurosciencejobs(page_url: str) -> list[BioJobItem]:
    """Fetch European science/biotech/bioengineering listings from EuroScienceJobs."""
    jobs: list[BioJobItem] = []
    seen: set[str] = set()
    try:
        resp = _http_get(page_url)
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "/job_display/" not in href:
                continue
            full_url = urljoin("https://www.eurosciencejobs.com", href)
            if full_url in seen:
                continue
            title = " ".join(a.get_text(" ", strip=True).split())
            if len(title) < 6:
                continue
            seen.add(full_url)
            card = a.find_parent(["div", "li", "article"])
            card_txt = " ".join(card.get_text(" ", strip=True).split()) if card else ""
            jobs.append(
                BioJobItem(
                    id=_make_id("EuroScienceJobs", full_url, title),
                    source="EuroScienceJobs (EU)",
                    title=title,
                    company="EuroScienceJobs",
                    location="Europe",
                    url=full_url,
                    description=card_txt[:600],
                )
            )
    except Exception as exc:
        print(f"[EuroScienceJobs] Hata: {exc}")
    return jobs


def fetch_rss(name: str, feed_url: str) -> list[BioJobItem]:
    jobs: list[BioJobItem] = []
    try:
        resp = requests.get(feed_url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries[:35]:
            title = " ".join((entry.get("title") or "").split())
            url = (entry.get("link") or "").strip()
            if not title or not url:
                continue
            summary = entry.get("summary") or entry.get("description") or ""
            jobs.append(
                BioJobItem(
                    id=_make_id(name, url, title),
                    source=name,
                    title=title,
                    company=entry.get("author") or "",
                    location="",
                    url=url,
                    description=BeautifulSoup(summary, "html.parser").get_text(" "),
                    published_at=entry.get("published") or "",
                )
            )
    except Exception as exc:
        print(f"[RSS:{name}] Hata: {exc}")
    return jobs


def collect_all_jobs(config: dict) -> list[BioJobItem]:
    src = config.get("sources", {})
    all_jobs: list[BioJobItem] = []
    if src.get("arbeitnow", True):
        all_jobs.extend(fetch_arbeitnow())
    if src.get("remotive", True):
        all_jobs.extend(fetch_remotive())
    if src.get("himalayas", True):
        all_jobs.extend(fetch_himalayas())
    if src.get("jobicy", True):
        all_jobs.extend(fetch_jobicy())
    for url in src.get("eurosciencejobs", []):
        all_jobs.extend(fetch_eurosciencejobs(url))
    for feed in src.get("rss_feeds", []):
        all_jobs.extend(fetch_rss(feed["name"], feed["url"]))
    return all_jobs
