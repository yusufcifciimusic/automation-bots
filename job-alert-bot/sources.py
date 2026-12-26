from datetime import datetime, timedelta
from email import message_from_bytes
from email.header import decode_header
import hashlib
import imaplib
import os
import re
from urllib.parse import urljoin
import feedparser
import requests
from bs4 import BeautifulSoup

from filters import JobItem

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}
TIMEOUT = 15


def _make_id(source: str, url: str, title: str) -> str:
    raw = f"{source}:{url or title}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:24]


def fetch_remoteok() -> list[JobItem]:
    """Fetch remote jobs from RemoteOK public JSON API."""
    jobs: list[JobItem] = []
    try:
        resp = requests.get(
            "https://remoteok.com/api", headers=HEADERS, timeout=TIMEOUT
        )
        resp.raise_for_status()
        data = resp.json()
        for item in data[1:]:
            if not isinstance(item, dict):
                continue
            title = item.get("position") or ""
            url = item.get("url") or ""
            if not title or not url:
                continue
            tags = " ".join(item.get("tags") or [])
            jobs.append(
                JobItem(
                    id=_make_id("RemoteOK", url, title),
                    source="RemoteOK",
                    title=title,
                    company=item.get("company") or "Bilinmiyor",
                    location=item.get("location") or "Remote",
                    url=url,
                    description=f"{tags} {item.get('description', '')}",
                    published_at=item.get("date") or "",
                )
            )
    except Exception as exc:
        print(f"[RemoteOK] Hata: {exc}")
    return jobs


def fetch_remotive() -> list[JobItem]:
    """Fetch remote jobs from Remotive public JSON API."""
    jobs: list[JobItem] = []
    try:
        resp = requests.get(
            "https://remotive.com/api/remote-jobs?limit=100",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("jobs", []):
            title = item.get("title") or ""
            url = item.get("url") or ""
            if not title or not url:
                continue
            jobs.append(
                JobItem(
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


def fetch_himalayas() -> list[JobItem]:
    """Fetch remote jobs from Himalayas public JSON API."""
    jobs: list[JobItem] = []
    try:
        resp = requests.get(
            "https://himalayas.app/jobs/api?limit=50",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        for item in resp.json().get("jobs", []):
            title = item.get("title") or ""
            url = item.get("applicationLink") or item.get("guid") or ""
            if not title or not url:
                continue
            locs = item.get("locationRestrictions") or []
            loc_str = ", ".join(locs) if isinstance(locs, list) and locs else "Remote"
            pub = item.get("pubDate")
            pub_str = (
                datetime.fromtimestamp(pub).isoformat()
                if isinstance(pub, (int, float))
                else str(pub or "")
            )
            jobs.append(
                JobItem(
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


def fetch_jobicy() -> list[JobItem]:
    """Fetch remote jobs from Jobicy public JSON API."""
    jobs: list[JobItem] = []
    try:
        resp = requests.get(
            "https://jobicy.com/api/v2/remote-jobs?count=50",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        for item in resp.json().get("jobs", []):
            title = item.get("jobTitle") or ""
            url = item.get("url") or ""
            if not title or not url:
                continue
            jobs.append(
                JobItem(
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


def fetch_rss(name: str, feed_url: str) -> list[JobItem]:
    """Fetch jobs from any RSS/Atom feed (WeWorkRemotely, GameJobs, Google Alerts, etc.)."""
    jobs: list[JobItem] = []
    try:
        resp = requests.get(feed_url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries:
            title = entry.get("title") or ""
            url = entry.get("link") or ""
            if not title or not url:
                continue
            summary = entry.get("summary") or entry.get("description") or ""
            jobs.append(
                JobItem(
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


def fetch_html_page(name: str, page_url: str) -> list[JobItem]:
    """Extract links from university career or municipality announcement pages."""
    jobs: list[JobItem] = []
    if not page_url:
        return jobs
    try:
        resp = requests.get(page_url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for anchor in soup.find_all("a", href=True):
            title = " ".join(anchor.get_text(" ").split())
            if len(title) < 8:
                continue
            full_url = urljoin(page_url, anchor["href"])
            jobs.append(
                JobItem(
                    id=_make_id(name, full_url, title),
                    source=name,
                    title=title,
                    company=name,
                    location="",
                    url=full_url,
                    description="",
                )
            )
    except Exception as exc:
        print(f"[HTML:{name}] Hata: {exc}")
    return jobs


def _decode_mime(value: str) -> str:
    parts = decode_header(value or "")
    out: list[str] = []
    for chunk, enc in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(enc or "utf-8", errors="ignore"))
        else:
            out.append(chunk)
    return "".join(out)


def fetch_gmail_alerts(gmail_cfg: dict) -> list[JobItem]:
    """Read recent job alert emails from Gmail via IMAP without marking them read."""
    addr = os.getenv("GMAIL_ADDRESS", "").strip()
    app_pw = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    if not addr or not app_pw or addr.startswith("BURAYA") or app_pw.startswith("BURAYA"):
        return []

    days_back = int(gmail_cfg.get("days_back", 3))
    senders = [s.lower() for s in gmail_cfg.get("sender_filters", [])]
    since_str = (datetime.utcnow() - timedelta(days=days_back)).strftime("%d-%b-%Y")
    jobs: list[JobItem] = []

    try:
        with imaplib.IMAP4_SSL("imap.gmail.com") as mail:
            mail.login(addr, app_pw)
            mail.select("INBOX", readonly=True)
            status, data = mail.search(None, f'(SINCE "{since_str}")')
            if status != "OK" or not data or not data[0]:
                return []

            msg_ids = data[0].split()[-50:]
            for msg_id in reversed(msg_ids):
                st, msg_data = mail.fetch(msg_id, "(BODY.PEEK[])")
                if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                msg = message_from_bytes(msg_data[0][1])
                from_hdr = _decode_mime(msg.get("From", ""))
                if senders and not any(s in from_hdr.lower() for s in senders):
                    continue

                subject = _decode_mime(msg.get("Subject", "")) or "Is Ilani Bildirimi"
                subj_lower = subject.lower()
                ignore_subjects = (
                    "verify your email",
                    "confirm your email",
                    "security alert",
                    "password",
                    "sign-in",
                    "two-step",
                    "verification code",
                    "dogrulama",
                    "doğrulama",
                    "sifre",
                    "şifre",
                    "welcome to",
                    "hos geldiniz",
                    "hoş geldiniz",
                )
                if any(bad in subj_lower for bad in ignore_subjects):
                    continue

                is_job_sender = any(
                    k in from_hdr.lower()
                    for k in ("jobalerts", "jobs-listings", "indeed.com", "kariyer.net", "googlealerts")
                )
                has_job_subject = any(
                    k in subj_lower
                    for k in ("job", "jobs", "ilan", "staj", "intern", "hiring", "alert", "career", "pozisyon")
                )
                if not (is_job_sender or has_job_subject):
                    continue

                date_hdr = msg.get("Date", "")
                body_text = ""
                first_url = ""
                best_job_url = ""

                parts = msg.walk() if msg.is_multipart() else [msg]
                for part in parts:
                    ctype = part.get_content_type()
                    if ctype not in ("text/plain", "text/html"):
                        continue
                    payload = part.get_payload(decode=True)
                    if not payload:
                        continue
                    charset = part.get_content_charset() or "utf-8"
                    decoded = payload.decode(charset, errors="ignore")
                    if ctype == "text/html":
                        soup = BeautifulSoup(decoded, "html.parser")
                        for a in soup.find_all("a", href=True):
                            href = a["href"]
                            if not href.startswith("http") or any(
                                skip in href.lower()
                                for skip in ("unsubscribe", "preferences", "help", "privacy", "login", "signup")
                            ):
                                continue
                            if not first_url:
                                first_url = href
                            if not best_job_url and any(
                                pat in href.lower()
                                for pat in ("/jobs/view/", "/comm/jobs/", "viewjob", "is-ilani", "google.com/url")
                            ):
                                best_job_url = href
                        body_text += " " + soup.get_text(" ")
                    else:
                        body_text += " " + decoded
                        if not first_url:
                            m = re.search(r"https?://\S+", decoded)
                            if m:
                                first_url = m.group(0).rstrip(").>,")

                url = best_job_url or first_url
                if not url:
                    continue
                # Strip LinkedIn/Indeed digest alert footer lines that repeat alert search query names
                cleaned_body = re.sub(
                    r"(?im)^.*(?:iş uyarınız|is uyariniz|job alert for|search-results/\?keywords=).*$",
                    " ",
                    body_text,
                )
                jobs.append(
                    JobItem(
                        id=_make_id("Gmail", url, subject),
                        source="Gmail Alert",
                        title=subject,
                        company=from_hdr.split("<")[0].strip() or "Gmail",
                        location="",
                        url=url,
                        description=cleaned_body[:1200],
                        published_at=date_hdr,
                    )
                )
    except Exception as exc:
        print(f"[Gmail] Hata: {exc}")
    return jobs


def is_listing_active(url: str) -> bool:
    """Return False if the target job URL clearly returns 404/410 or an expired notice."""
    if not url or url.startswith("https://mail.google.com/"):
        return True
    try:
        resp = requests.get(url, headers=HEADERS, timeout=8, allow_redirects=True)
        if resp.status_code in (404, 410):
            return False
        if resp.status_code == 200:
            snippet = resp.text[:6000].lower()
            expired_markers = (
                "no longer accepting applications",
                "this job has expired",
                "job is no longer available",
                "position has been filled",
                "ilan yayindan kaldirilmistir",
                "ilan yayından kaldırılmıştır",
                "basvurular kapanmistir",
                "başvurular kapanmıştır",
            )
            if any(m in snippet for m in expired_markers):
                return False
    except Exception:
        # Network timeouts or anti-bot blocks (e.g. 403/999) should not drop valid links.
        return True
    return True


def collect_all_jobs(config: dict) -> list[JobItem]:
    """Collect jobs from all enabled sources in config."""
    sources_cfg = config.get("sources", {})
    all_jobs: list[JobItem] = []

    if sources_cfg.get("remoteok", False):
        all_jobs.extend(fetch_remoteok())

    if sources_cfg.get("remotive", False):
        all_jobs.extend(fetch_remotive())

    if sources_cfg.get("himalayas", False):
        all_jobs.extend(fetch_himalayas())

    if sources_cfg.get("jobicy", False):
        all_jobs.extend(fetch_jobicy())

    for feed in sources_cfg.get("rss_feeds", []):
        if feed.get("url"):
            all_jobs.extend(fetch_rss(feed.get("name", "RSS"), feed["url"]))

    for page in sources_cfg.get("html_pages", []):
        if page.get("enabled", True) and page.get("url"):
            all_jobs.extend(fetch_html_page(page.get("name", "Web"), page["url"]))

    gmail_cfg = sources_cfg.get("gmail_imap", {})
    if gmail_cfg.get("enabled", False):
        all_jobs.extend(fetch_gmail_alerts(gmail_cfg))

    return all_jobs
