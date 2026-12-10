import argparse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv

import db
from filters import matches_config
from notifier import fetch_latest_chat_id, format_job_message, send_telegram_message
from sources import collect_all_jobs, is_listing_active

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "bot.log"

logger = logging.getLogger("job_alert_bot")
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
    """Run one fetch-filter-notify cycle and return (sent_count, failed_count)."""
    jobs = collect_all_jobs(config)
    max_age_days = int(config.get("max_age_days", 7))
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    sent_count = 0
    failed_count = 0

    for job in jobs:
        if db.is_seen(job.id):
            continue
        dt = _parse_dt(job.published_at)
        if dt and dt < cutoff:
            continue
        ok, tags = matches_config(job, config)
        if not ok:
            continue
        if not is_listing_active(job.url):
            continue

        msg = format_job_message(job, tags)
        if dry_run:
            print(f"[DRY-RUN] {job.source} | {job.title} | {job.url}")
            sent_count += 1
        else:
            if send_telegram_message(token, chat_id, msg):
                db.mark_seen(job.id, job.source, job.title, job.url)
                sent_count += 1
                time.sleep(0.5)
            else:
                failed_count += 1

    logger.info(
        f"[Ozet] Taranan: {len(jobs)} | Yeni eslesen: {sent_count} | Hatali: {failed_count} | Toplam kayit: {db.count_seen()}"
    )
    return sent_count, failed_count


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


def send_weekly_summary(config: dict, token: str, chat_id: str, days: int = 21) -> int:
    """Send unseen jobs from the last N days plus a weekly grouped summary. Returns failed message count."""
    jobs = collect_all_jobs(config)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    buckets: dict[str, list[tuple]] = {
        "Son 7 Gun (1. Hafta)": [],
        "8-14 Gun Once (2. Hafta)": [],
        "15-21 Gun Once (3. Hafta)": [],
    }
    sent_individual = 0
    failed_count = 0

    for job in jobs:
        ok, tags = matches_config(job, config)
        if not ok:
            continue
        dt = _parse_dt(job.published_at)
        if dt and dt < cutoff:
            continue

        age_days = (now - dt).days if dt else 0
        if age_days <= 7:
            bucket = "Son 7 Gun (1. Hafta)"
        elif age_days <= 14:
            bucket = "8-14 Gun Once (2. Hafta)"
        else:
            bucket = "15-21 Gun Once (3. Hafta)"
        buckets[bucket].append((job, tags, dt))

        if not db.is_seen(job.id):
            if send_telegram_message(token, chat_id, format_job_message(job, tags)):
                db.mark_seen(job.id, job.source, job.title, job.url)
                sent_individual += 1
                time.sleep(0.5)
            else:
                failed_count += 1

    lines = [f"📊 <b>Son {days} Gunluk Haftalik Ozet</b>"]
    total = 0
    for label, items in buckets.items():
        lines.append(f"\n<b>{label} ({len(items)} ilan)</b>")
        if not items:
            lines.append("• Eslesen ilan yok")
            continue
        for job, tags, dt in items:
            total += 1
            date_str = dt.strftime("%Y-%m-%d") if dt else "Tarih yok"
            title = html.escape(job.title)
            company = html.escape(job.company)
            loc = html.escape(job.location or "Remote/Belirtilmemis")
            tag_str = html.escape(", ".join(dict.fromkeys(tags))[:80])
            url = html.escape(job.url)
            lines.append(
                f"• <b>{title}</b> — {company} ({loc}, {date_str})\n"
                f"  Kaynak: {html.escape(job.source)} | Etiket: <code>{tag_str}</code>\n"
                f"  🔗 <a href=\"{url}\">Ilan Linki</a>"
            )

    # Split along line boundaries so HTML tags are never cut mid-tag.
    chunk = ""
    for line in lines:
        if len(chunk) + len(line) + 1 > 3800:
            if chunk:
                if not send_telegram_message(token, chat_id, chunk):
                    failed_count += 1
                time.sleep(0.5)
            chunk = line
        else:
            chunk = f"{chunk}\n{line}" if chunk else line
    if chunk:
        if not send_telegram_message(token, chat_id, chunk):
            failed_count += 1
        time.sleep(0.5)

    print(f"[Haftalik Ozet] Taranan: {len(jobs)} | 3 haftalik eslesen: {total} | Yeni gonderilen: {sent_individual} | Hatali: {failed_count}")
    return failed_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Audio & Game Audio Telegram Job Alert Bot")
    parser.add_argument("--once", action="store_true", help="Tek sefer calistir ve cik")
    parser.add_argument("--dry-run", action="store_true", help="Telegram'a atmadan terminalde goster")
    parser.add_argument("--weekly-summary", action="store_true", help="Son 3 haftalik ilanlari ve haftalik ozeti gonder")
    parser.add_argument("--get-chat-id", action="store_true", help="Botunuza yazilan son mesajdan Chat ID bul")
    parser.add_argument("--test-telegram", action="store_true", help="Telegram'a test mesaji gonder")
    args = parser.parse_args()

    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if args.get_chat_id:
        if not token or token.startswith("BURAYA"):
            print("Once .env dosyasina TELEGRAM_BOT_TOKEN yazin.")
            return
        found = fetch_latest_chat_id(token)
        print(f"Bulunan CHAT_ID: {found}" if found else "Mesaj bulunamadi. Once Telegram'dan botunuza /start yazin.")
        return

    if args.test_telegram:
        if not token or not chat_id:
            print(".env icinde TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID gerekli.")
            sys.exit(1)
        ok = send_telegram_message(token, chat_id, "✅ <b>Job Alert Bot</b> baglantisi basarili!")
        print("Test mesaji gonderildi." if ok else "Test mesaji gonderilemedi.")
        if not ok:
            sys.exit(1)
        return

    if not args.dry_run and (not token or not chat_id or token.startswith("BURAYA")):
        print("Hata: .env dosyasini olusturup TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID girin (veya --dry-run kullanin).")
        sys.exit(1)

    db.init_db()
    config = load_config()
    interval = int(config.get("poll_interval_seconds", 300))

    if args.weekly_summary:
        failed = send_weekly_summary(config, token, chat_id, days=21)
        if failed > 0:
            sys.exit(1)
        return

    if args.once or args.dry_run:
        _, failed = run_cycle(config, token, chat_id, dry_run=args.dry_run)
        if failed > 0:
            sys.exit(1)
        return

    print(f"Bot basladi. Kontrol araligi: {interval} saniye.")
    while True:
        config = load_config()
        run_cycle(config, token, chat_id, dry_run=False)
        time.sleep(interval)


if __name__ == "__main__":
    main()
