import html
import time
import requests

from filters import BioJobItem


def send_telegram_message(token: str, chat_id: str, text: str) -> bool:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    targets = [cid.strip() for cid in (chat_id or "").split(",") if cid.strip()]
    if not targets:
        return False

    all_ok = True
    for target_id in targets:
        payload = {
            "chat_id": target_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        sent = False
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
                    print(f"[Telegram] API hatasi ({resp.status_code}, {target_id}): {resp.text}")
                    break
                sent = True
                break
            except requests.exceptions.RequestException as exc:
                if attempt < 3:
                    time.sleep(attempt * 2)
                    continue
                print(f"[Telegram] Baglanti hatasi ({target_id}): {exc}")
        if not sent:
            all_ok = False
    return all_ok


def format_job_message(job: BioJobItem, matched_tags: list[str]) -> str:
    title = html.escape(job.title)
    company = html.escape(job.company or "Belirtilmemiş")
    location = html.escape(job.location or "Avrupa / Körfez / Remote")
    source = html.escape(job.source)
    tags = html.escape(", ".join(dict.fromkeys(matched_tags))[:120])
    url = html.escape(job.url)
    return (
        f"🧬 <b>Yeni Biyomühendislik İlanı ({source})</b>\n"
        f"<b>Pozisyon:</b> {title}\n"
        f"<b>Şirket:</b> {company}\n"
        f"<b>Konum:</b> {location}\n"
        f"<b>Eşleşen:</b> <code>{tags}</code>\n"
        f"🔗 <a href=\"{url}\">İlana Git</a>"
    )


def fetch_latest_chat_id(token: str) -> str | None:
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        results = resp.json().get("result", [])
        if not results:
            return None
        last = results[-1]
        msg = last.get("message") or last.get("channel_post") or last.get("my_chat_member") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        return str(chat_id) if chat_id is not None else None
    except Exception as exc:
        print(f"[Telegram] getUpdates hatasi: {exc}")
        return None
