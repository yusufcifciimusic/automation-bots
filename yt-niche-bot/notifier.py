import html
import re
import time
import requests
from analyzer import AnalyzedTopic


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


def format_topic_message(topic: AnalyzedTopic, rank: int = 1) -> str:
    """Format a ranked, proof-backed X YouTube niche post for Telegram."""
    item = topic.item
    clean_title = re.sub(r"\s*-\s*X\s*$", "", item.title).strip()
    title = html.escape(clean_title)
    niche = html.escape(topic.niche_name)
    angle = html.escape(topic.video_angle)
    lang_reach = html.escape(topic.language_reach)
    proof = html.escape(", ".join(topic.proof_metrics[:5]))
    url = html.escape(item.url)

    is_yt = item.source.startswith("YouTube Outlier")
    content_label = "📺 <b>YouTube Videosu:</b>" if is_yt else "📝 <b>X Gönderisi:</b>"
    link_label = "YouTube Videosuna Git" if is_yt else "X Gönderisine Git"

    return (
        f"🏆 <b>#{rank} | Kanıtlı YT Niş & Otomasyon</b> (Skor: {topic.score})\n"
        f"🎯 <b>Niş:</b> {niche} ({angle})\n"
        f"🌍 <b>Dil & Hitap Gücü:</b> {lang_reach}\n"
        f"📈 <b>Kanıtlanan Başarı:</b> <code>{proof}</code>\n"
        f"{content_label} {title}\n"
        f"🔗 <a href=\"{url}\">{link_label}</a>"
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
