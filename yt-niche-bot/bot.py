import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import time
from dotenv import load_dotenv

from analyzer import AnalyzedTopic, analyze_topic
import db
from notifier import fetch_latest_chat_id, format_topic_message, send_telegram_message
from sources import collect_all_topics

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "bot.log"

logger = logging.getLogger("yt_niche_bot")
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
    """Collect, score, and send top unseen YouTube niche/trend topics."""
    raw_items = collect_all_topics(config)
    candidates: list[AnalyzedTopic] = []

    for item in raw_items:
        if db.is_seen(item.id):
            continue
        analyzed = analyze_topic(item, config)
        if analyzed:
            candidates.append(analyzed)

    candidates.sort(key=lambda x: x.score, reverse=True)
    max_items = int(config.get("max_items_per_cycle", 8))
    selected = candidates[:max_items]

    sent_count = 0
    failed_count = 0
    for rank, topic in enumerate(selected, start=1):
        item = topic.item
        if dry_run:
            proof_str = ", ".join(topic.proof_metrics)
            print(
                f"[DRY-RUN] #{rank} Skor:{topic.score} | {topic.niche_name} | {topic.language_reach} | Kanit:[{proof_str}] | {item.title[:100]}"
            )
            sent_count += 1
        else:
            msg = format_topic_message(topic, rank=rank)
            if send_telegram_message(token, chat_id, msg):
                db.mark_seen(item.id, item.source, topic.niche_name, item.title, item.url)
                sent_count += 1
                time.sleep(0.5)
            else:
                failed_count += 1

    logger.info(
        f"[Ozet] Taranan: {len(raw_items)} | Uygun: {len(candidates)} | Gonderilen: {sent_count} | Hatali: {failed_count} | Toplam kayit: {db.count_seen()}"
    )
    return sent_count, failed_count


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube Otomasyon & Nis Konu Telegram Botu")
    parser.add_argument("--once", action="store_true", help="Tek sefer calistir ve cik")
    parser.add_argument("--dry-run", action="store_true", help="Telegram'a atmadan terminalde goster")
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
        print(f"Bulunan CHAT_ID: {found}" if found else "Mesaj bulunamadi. Once Telegram'dan gruba/bota mesaj yazin.")
        return

    if args.test_telegram:
        if not token or not chat_id:
            print(".env icinde TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID gerekli.")
            sys.exit(1)
        ok = send_telegram_message(token, chat_id, "✅ <b>YT Nis Botu</b> baglantisi basarili!")
        print("Test mesaji gonderildi." if ok else "Test mesaji gonderilemedi.")
        if not ok:
            sys.exit(1)
        return

    if not args.dry_run and (not token or not chat_id or token.startswith("BURAYA")):
        print("Hata: .env dosyasini olusturup TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID girin (veya --dry-run kullanin).")
        sys.exit(1)

    db.init_db()
    config = load_config()
    interval = int(config.get("poll_interval_seconds", 1800))

    if args.once or args.dry_run:
        _, failed = run_cycle(config, token, chat_id, dry_run=args.dry_run)
        if failed > 0:
            sys.exit(1)
        return

    print(f"YT Nis Botu basladi. Kontrol araligi: {interval} saniye.")
    while True:
        config = load_config()
        run_cycle(config, token, chat_id, dry_run=False)
        time.sleep(interval)


if __name__ == "__main__":
    main()
