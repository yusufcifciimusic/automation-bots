import html
import time
import requests

from sources import MasterProgram


def send_telegram_message(token: str, chat_id: str, text: str) -> bool:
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
    return False


def format_program_message(prog: MasterProgram, tags: list[str], country: str) -> str:
    title = html.escape(prog.title)
    source = html.escape(prog.source)
    tag_str = html.escape(", ".join(dict.fromkeys(tags)))
    url = html.escape(prog.url)
    lines = [
        f"🎓 <b>Audio Master Programı | {html.escape(country)}</b>",
        f"🏫 <b>Program:</b> {title}",
    ]
    if prog.status_note:
        lines.append(f"📌 <b>Durum:</b> {html.escape(prog.status_note)}")
    if tag_str:
        lines.append(f"🏷️ <b>Alan:</b> <code>{tag_str}</code>")
    lines.append(f"📍 <b>Kaynak:</b> {source}")
    lines.append(f"🔗 <a href=\"{url}\">Programa / Başvuruya Git</a>")
    return "\n".join(lines)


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
