import html
import time
import requests
from filters import JobItem


def send_telegram_message(token: str, chat_id: str, text: str) -> bool:
    """Send an HTML-formatted message via Telegram Bot API with retry on transient errors."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    for attempt in range(1, 4):
        try:
            resp = requests.post(url, json=payload, timeout=15)
            if resp.status_code == 429:
                retry_after = int(resp.json().get("parameters", {}).get("retry_after", 5))
                time.sleep(retry_after + 1)
                continue
            if resp.status_code >= 500 and attempt < 3:
                time.sleep(attempt * 2)
                continue
            if not resp.ok:
                print(f"[Telegram] API hatasi ({resp.status_code}): {resp.text}")
                return False
            return True
        except requests.exceptions.RequestException as exc:
            if attempt < 3:
                time.sleep(attempt * 2)
                continue
            print(f"[Telegram] Baglanti hatasi: {exc}")
            return False
        except Exception as exc:
            print(f"[Telegram] Beklenmeyen hata: {exc}")
            return False
    return False


def format_job_message(job: JobItem, matched_tags: list[str]) -> str:
    """Format a job listing cleanly for Telegram."""
    title = html.escape(job.title)
    company = html.escape(job.company)
    location = html.escape(job.location or "Belirtilmemis")
    source = html.escape(job.source)
    tags = html.escape(", ".join(dict.fromkeys(matched_tags))[:120])
    url = html.escape(job.url)

    return (
        f"🎧 <b>Yeni Ilan ({source})</b>\n"
        f"<b>Pozisyon:</b> {title}\n"
        f"<b>Sirket:</b> {company}\n"
        f"<b>Konum:</b> {location}\n"
        f"<b>Eslesen:</b> <code>{tags}</code>\n"
        f"🔗 <a href=\"{url}\">Ilana Git</a>"
    )


def fetch_latest_chat_id(token: str) -> str | None:
    """Fetch the most recent chat_id from getUpdates to help initial setup."""
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        results = resp.json().get("result", [])
        if not results:
            return None
        last = results[-1]
        msg = last.get("message") or last.get("channel_post") or {}
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        return str(chat_id) if chat_id is not None else None
    except Exception as exc:
        print(f"[Telegram] getUpdates hatasi: {exc}")
        return None
