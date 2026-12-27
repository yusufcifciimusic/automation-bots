import argparse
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
from filters import matches_program
from notifier import fetch_latest_chat_id, format_program_message, send_telegram_message
from sources import collect_all_programs

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "bot.log"

logger = logging.getLogger("audio_master_bot")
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


def run_cycle(config: dict, token: str, chat_id: str, dry_run: bool = False) -> tuple[int, int]:
    programs = collect_all_programs(config)
    max_items = int(config.get("max_items_per_cycle", 8))
    sent_count = 0
    failed_count = 0

    for prog in programs:
        if db.is_seen(prog.id):
            continue
        ok, tags, country = matches_program(prog, config)
        if not ok:
            continue

        if dry_run:
            print(f"[DRY-RUN] {country} | {prog.source} | {prog.title[:80]} -> {prog.url[:65]}")
            sent_count += 1
            if sent_count >= max_items:
                break
        else:
            msg = format_program_message(prog, tags, country)
            if send_telegram_message(token, chat_id, msg):
                db.mark_seen(prog.id, prog.source, country, prog.title, prog.url)
                sent_count += 1
                time.sleep(0.5)
                if sent_count >= max_items:
                    break
            else:
                failed_count += 1

    logger.info(
        f"[Ozet] Taranan: {len(programs)} | Gonderilen: {sent_count} | Hatali: {failed_count} | Toplam kayit: {db.count_seen()}"
    )
    return sent_count, failed_count


def send_weekly_summary(token: str, chat_id: str, days: int = 7) -> int:
    with db._connect() as conn:
        rows = conn.execute(
            """
            SELECT country, title, url, created_at
            FROM seen_programs
            WHERE created_at >= datetime('now', ?)
            ORDER BY created_at DESC
            LIMIT 40
            """,
            (f"-{days} days",),
        ).fetchall()

    if not rows:
        return 0 if send_telegram_message(token, chat_id, "🎓 <b>Haftalık Audio Master Özeti</b>\nSon 7 günde yeni program düşmedi.") else 1

    lines = [f"🎓 <b>Son {days} Günlük Audio Master Özeti ({len(rows)} program)</b>\n"]
    for country, title, url, created_at in rows:
        lines.append(
            f"• <b>{html.escape(country or 'Avrupa')}</b> ({(created_at or '')[:10]})\n"
            f"  {html.escape((title or '')[:95])}\n"
            f"  🔗 <a href=\"{html.escape(url or '')}\">Programa Git</a>"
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
    parser = argparse.ArgumentParser(description="Avrupa Audio Master Programlari Telegram Botu")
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
        ok = send_telegram_message(token, chat_id, "✅ <b>Audio Master Bot</b> aktif!")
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
