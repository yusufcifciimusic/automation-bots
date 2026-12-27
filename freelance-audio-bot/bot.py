import argparse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import time
from dotenv import load_dotenv

import db
from filters import matches_gig
from notifier import fetch_latest_chat_id, format_gig_message, send_telegram_message
from sources import collect_all_gigs

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "bot.log"

logger = logging.getLogger("freelance_audio_bot")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _fmt = logging.Formatter("%(asctime)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    _fh = RotatingFileHandler(LOG_PATH, maxBytes=512_000, backupCount=1, encoding="utf-8")
    _fh.setFormatter(_fmt)
    _sh = logging.StreamHandler()
    _sh.setFormatter(_fmt)
    logger.addHandler(_fh)
    logger.addHandler(_sh)


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_dt(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def run_cycle(config: dict, token: str, chat_id: str, dry_run: bool = False) -> tuple[int, int]:
    gigs = collect_all_gigs(config)
    cutoff = datetime.now(timezone.utc) - timedelta(days=int(config.get("max_age_days", 7)))
    max_items = int(config.get("max_items_per_cycle", 10))
    sent_count = 0
    failed_count = 0

    for gig in gigs:
        if db.is_seen(gig.id):
            continue
        dt = _parse_dt(gig.published_at)
        if dt and dt < cutoff:
            continue
        ok, tags = matches_gig(gig, config)
        if not ok:
            continue

        if dry_run:
            print(f"[DRY-RUN] {gig.source} | {gig.budget or '-'} | {gig.title[:75]} -> {gig.url[:60]}")
            sent_count += 1
            if sent_count >= max_items:
                break
        else:
            msg = format_gig_message(gig, tags)
            if send_telegram_message(token, chat_id, msg):
                db.mark_seen(gig.id, gig.source, gig.title, gig.url)
                sent_count += 1
                time.sleep(0.5)
                if sent_count >= max_items:
                    break
            else:
                failed_count += 1

    logger.info(
        f"[Ozet] Taranan: {len(gigs)} | Gonderilen: {sent_count} | Hatali: {failed_count} | Toplam kayit: {db.count_seen()}"
    )
    return sent_count, failed_count


def send_weekly_summary(token: str, chat_id: str, days: int = 7) -> int:
    with db._connect() as conn:
        rows = conn.execute(
            """
            SELECT source, title, url, created_at
            FROM seen_gigs
            WHERE created_at >= datetime('now', ?)
            ORDER BY created_at DESC
            LIMIT 40
            """,
            (f"-{days} days",),
        ).fetchall()

    if not rows:
        return 0 if send_telegram_message(token, chat_id, "⚡ <b>Haftalık Freelance Audio Özeti</b>\nSon 7 günde yeni proje düşmedi.") else 1

    lines = [f"⚡ <b>Son {days} Günlük Freelance Audio Özeti ({len(rows)} proje)</b>\n"]
    for src, title, url, created_at in rows:
        lines.append(
            f"• <b>{html.escape((title or '')[:95])}</b> ({(created_at or '')[:10]})\n"
            f"  Kaynak: {html.escape(src or '')} | 🔗 <a href=\"{html.escape(url or '')}\">Projeye Git</a>"
        )

    failed = 0
    chunk = ""
    for line in lines:
        if len(chunk) + len(line) + 1 > 3800:
            if chunk:
                if not send_telegram_message(token, chat_id, chunk):
                    failed += 1
                time.sleep(0.5)
            chunk = line
        else:
            chunk = f"{chunk}\n{line}" if chunk else line
    if chunk and not send_telegram_message(token, chat_id, chunk):
        failed += 1
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description="Freelance Kapan Alir Audio Telegram Botu")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--weekly-summary", action="store_true")
    parser.add_argument("--get-chat-id", action="store_true")
    parser.add_argument("--test-telegram", action="store_true")
    args = parser.parse_args()

    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if args.get_chat_id:
        if not token or token.startswith("BURAYA"):
            print("Once TELEGRAM_BOT_TOKEN girin.")
            sys.exit(1)
        found = fetch_latest_chat_id(token)
        print(f"CHAT_ID={found}" if found else "Mesaj bulunamadi. Bota /start yazin.")
        return

    if args.test_telegram:
        if not token or not chat_id:
            sys.exit(1)
        ok = send_telegram_message(token, chat_id, "✅ <b>Freelance Audio Hızlı Teklif Botu</b> aktif!")
        print("Test mesaji gonderildi." if ok else "Gonderilemedi.")
        if not ok:
            sys.exit(1)
        return

    if not args.dry_run and (not token or not chat_id or token.startswith("BURAYA")):
        print("Hata: TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID gerekli.")
        sys.exit(1)

    db.init_db()
    config = load_config()
    if args.weekly_summary:
        if send_weekly_summary(token, chat_id, days=7) > 0:
            sys.exit(1)
        return
    if args.once or args.dry_run:
        _, failed = run_cycle(config, token, chat_id, dry_run=args.dry_run)
        if failed > 0:
            sys.exit(1)
        return


if __name__ == "__main__":
    main()
