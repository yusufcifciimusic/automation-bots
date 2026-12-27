import html
import time
import requests

from analyzer import ScoredDeal


def send_telegram_message(token: str, chat_id: str, text: str) -> bool:
    """Send an HTML-formatted deal alert via Telegram Bot API with retry on transient errors."""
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


def send_telegram_photo(token: str, chat_id: str, photo_url: str, caption: str) -> bool:
    """Send product photo + caption via Telegram Bot API, falling back to text on failure."""
    if not photo_url:
        return send_telegram_message(token, chat_id, caption)
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    safe_caption = caption[:1020]
    payload = {
        "chat_id": chat_id,
        "photo": photo_url,
        "caption": safe_caption,
        "parse_mode": "HTML",
    }
    for attempt in range(1, 3):
        try:
            resp = requests.post(url, json=payload, timeout=15)
            if resp.status_code == 429:
                retry_after = int(resp.json().get("parameters", {}).get("retry_after", 5))
                time.sleep(retry_after + 1)
                continue
            if resp.ok:
                return True
            break
        except requests.exceptions.RequestException:
            if attempt < 2:
                time.sleep(2)
                continue
            break
    return send_telegram_message(token, chat_id, caption)


def format_deal_message(deal: ScoredDeal) -> str:
    """Format a Turkish hot deal cleanly for Telegram."""
    item = deal.item
    title = html.escape(item.title)
    cat = html.escape(deal.category)
    source = html.escape(item.source)
    url = html.escape(item.url)

    lines = [
        f"🔥 <b>Sıcak Fırsat | {cat}</b>",
        f"📦 <b>Ürün:</b> {title}",
    ]

    price_parts: list[str] = []
    if item.price_text:
        price_parts.append(f"<b>{html.escape(item.price_text)}</b>")
    if item.prev_price_text:
        price_parts.append(f"(Önceki/Ort: <s>{html.escape(item.prev_price_text)}</s>)")
    if item.badge:
        price_parts.append(f"<i>[{html.escape(item.badge)}]</i>")
    elif item.discount_pct > 0:
        price_parts.append(f"<i>(%{item.discount_pct} İndirim)</i>")

    if price_parts:
        lines.append(f"💰 <b>Fiyat:</b> {' '.join(price_parts)}")

    if item.coupon:
        lines.append(f"🏷️ <b>Kupon Kodu:</b> <code>{html.escape(item.coupon)}</code>")

    lines.append(f"📍 <b>Kaynak:</b> {source}")
    lines.append(f"🔗 <a href=\"{url}\">Fırsata Git</a>")
    return "\n".join(lines)


def fetch_latest_group_or_chat(token: str) -> list[tuple[str, str, str]]:
    """Return recent (chat_id, chat_type, title) entries seen by the bot via getUpdates."""
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    out: list[tuple[str, str, str]] = []
    seen_ids: set[str] = set()
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        for upd in reversed(resp.json().get("result", [])):
            for key in ("message", "channel_post", "my_chat_member"):
                obj = upd.get(key) or {}
                chat = obj.get("chat") or {}
                cid = chat.get("id")
                if cid is None:
                    continue
                cid_str = str(cid)
                if cid_str in seen_ids:
                    continue
                seen_ids.add(cid_str)
                ctype = chat.get("type", "")
                ctitle = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
                out.append((cid_str, ctype, ctitle))
    except Exception as exc:
        print(f"[Telegram] getUpdates hatasi: {exc}")
    return out
