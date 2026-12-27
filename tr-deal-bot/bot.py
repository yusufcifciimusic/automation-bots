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

from analyzer import ScoredDeal, evaluate_deal
import db
from notifier import (
    fetch_latest_group_or_chat,
    format_deal_message,
    send_telegram_message,
    send_telegram_photo,
)
from sources import collect_all_deals, fetch_akakce_market_prices

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
LOG_PATH = BASE_DIR / "bot.log"

logger = logging.getLogger("tr_deal_bot")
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


def run_cycle(
    config: dict,
    token: str,
    chat_id: str,
    dry_run: bool = False,
    seed_backlog: bool = False,
) -> tuple[int, int]:
    """Collect, score, deduplicate, and send hot deals in Turkey."""
    raw_items = collect_all_deals(config)
    candidates: list[ScoredDeal] = []
    batch_fps: set[str] = set()

    for item in raw_items:
        scored = evaluate_deal(item, config)
        if not scored:
            continue
        if db.is_seen(item.id, scored.fingerprint):
            continue
        if scored.fingerprint and len(scored.fingerprint) >= 12:
            if scored.fingerprint in batch_fps:
                continue
            batch_fps.add(scored.fingerprint)
        candidates.append(scored)

    candidates.sort(key=lambda d: d.score, reverse=True)
    max_items = int(config.get("max_items_per_cycle", 5))

    # On initial seed, send top 3 live deals and mark older backlog seen to avoid initial flood.
    if seed_backlog:
        selected = candidates[:3]
        backlog = candidates[3:]
        for old in backlog:
            db.mark_seen(
                old.item.id,
                old.fingerprint,
                old.item.source,
                old.category,
                old.item.title,
                old.item.url,
                old.item.image_url,
                old.item.price_text,
                old.item.prev_price_text,
                old.item.discount_pct,
            )
    else:
        selected = candidates[:max_items]

    sent_count = 0
    failed_count = 0
    for rank, deal in enumerate(selected, start=1):
        it = deal.item
        if dry_run:
            print(
                f"[DRY-RUN] #{rank} Skor:{deal.score} | {deal.category} | {it.source} | "
                f"{it.price_text or '-'} (prev:{it.prev_price_text or '-'}) | img={'Y' if it.image_url else 'N'} | {it.title[:75]}"
            )
            sent_count += 1
        else:
            msg = format_deal_message(deal)
            if send_telegram_photo(token, chat_id, it.image_url, msg):
                db.mark_seen(
                    it.id,
                    deal.fingerprint,
                    it.source,
                    deal.category,
                    it.title,
                    it.url,
                    it.image_url,
                    it.price_text,
                    it.prev_price_text,
                    it.discount_pct,
                )
                sent_count += 1
                time.sleep(0.6)
            else:
                failed_count += 1

    logger.info(
        f"[Ozet] Taranan: {len(raw_items)} | Uygun yeni: {len(candidates)} | "
        f"Gonderilen: {sent_count} | Hatali: {failed_count} | Toplam kayit: {db.count_seen()}"
    )
    return sent_count, failed_count


def send_weekly_summary(token: str, chat_id: str, days: int = 7) -> int:
    """Send a visual weekly summary with photos, deal/previous prices, and live multi-store prices."""
    with db._connect() as conn:
        rows = conn.execute(
            """
            SELECT category, source, title, url, COALESCE(image_url, ''),
                   COALESCE(price_text, ''), COALESCE(prev_price_text, ''),
                   COALESCE(discount_pct, 0), created_at
            FROM seen_deals
            WHERE created_at >= datetime('now', ?)
            ORDER BY COALESCE(discount_pct, 0) DESC, created_at DESC
            LIMIT 15
            """,
            (f"-{days} days",),
        ).fetchall()

    if not rows:
        return 0 if send_telegram_message(token, chat_id, "📊 <b>Haftalık Fırsat Özeti</b>\nSon 7 günde yeni fırsat bulunamadı.") else 1

    failed = 0
    if not send_telegram_message(
        token,
        chat_id,
        f"📊 <b>Haftalık Sıcak Fırsatlar Özeti (Son {days} Günün En İyi {len(rows)} Ürünü)</b>\n"
        f"<i>Görseller, fırsat/önceki fiyatlar ve diğer sitelerdeki güncel fiyat karşılaştırmaları aşağıdadır:</i>",
    ):
        failed += 1

    for idx, (cat, source, title, url, img_url, price_txt, prev_txt, pct, created_at) in enumerate(rows, 1):
        offers, fallback_img = fetch_akakce_market_prices(title or "", url or "")
        photo = img_url or fallback_img
        date_str = (created_at or "")[:10]

        cap_lines = [
            f"🔥 <b>#{idx} | {html.escape(cat or 'Fırsat')}</b> ({date_str})",
            f"📦 <b>{html.escape((title or '')[:140])}</b>",
        ]
        if price_txt or prev_txt or pct:
            p_str = f"<b>{html.escape(price_txt or 'Belirtilmedi')}</b>"
            if prev_txt:
                p_str += f" (Önceki/Ort: <s>{html.escape(prev_txt)}</s>)"
            if pct:
                p_str += f" • <b>%{pct} indirim</b>"
            cap_lines.append(f"💰 <b>Fırsat Fiyatı:</b> {p_str}")

        if offers:
            cap_lines.append(f"🏪 <b>Diğer Sitelerde Güncel:</b> {html.escape(' | '.join(offers))}")
        else:
            cap_lines.append("🏪 <b>Diğer Sitelerde Güncel:</b> Güncel piyasa verisi linkte")

        cap_lines.append(f"📍 {html.escape(source or '')} • 🔗 <a href=\"{html.escape(url or '')}\">Fırsata Git</a>")
        caption = "\n".join(cap_lines)

        if not send_telegram_photo(token, chat_id, photo, caption):
            failed += 1
        time.sleep(0.8)

    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description="Turkiye Sicak Firsat & Indirim Telegram Botu")
    parser.add_argument("--once", action="store_true", help="Tek sefer calistir ve cik")
    parser.add_argument("--dry-run", action="store_true", help="Telegram'a atmadan terminalde goster")
    parser.add_argument("--weekly-summary", action="store_true", help="Son 7 gunluk haftalik ozeti gonder")
    parser.add_argument("--seed", action="store_true", help="Ilk kurulumda en iyi 3 firsati atip eski birikimi kaydet")
    parser.add_argument("--get-chat-id", action="store_true", help="Botun eklendigi son grup/kanal ID'lerini goster")
    parser.add_argument("--test-telegram", action="store_true", help="Telegram'a test mesaji gonder")
    args = parser.parse_args()

    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if args.get_chat_id:
        if not token or token.startswith("BURAYA"):
            print("Once TELEGRAM_BOT_TOKEN tanimlayin.")
            sys.exit(1)
        chats = fetch_latest_group_or_chat(token)
        if not chats:
            print("Henuz yeni grup mesaji gorunmuyor. Gruba botu ekleyip bir mesaj yazin.")
        else:
            for cid, ctype, ctitle in chats:
                print(f"CHAT_ID={cid} | tip={ctype} | ad={ctitle}")
        return

    if args.test_telegram:
        if not token or not chat_id:
            print(".env icinde TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID gerekli.")
            sys.exit(1)
        ok = send_telegram_message(
            token,
            chat_id,
            "✅ <b>Türkiye Sıcak Fırsat & İndirim Botu</b> aktif! Gerçek indirimler anlık olarak bu gruba düşecek.",
        )
        print("Test mesaji gonderildi." if ok else "Test mesaji gonderilemedi.")
        if not ok:
            sys.exit(1)
        return

    if not args.dry_run and (not token or not chat_id or token.startswith("BURAYA")):
        print("Hata: TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID gerekli (veya --dry-run kullanin).")
        sys.exit(1)

    db.init_db()
    config = load_config()
    interval = int(config.get("poll_interval_seconds", 300))

    if args.weekly_summary:
        if send_weekly_summary(token, chat_id, days=7) > 0:
            sys.exit(1)
        return

    if args.once or args.dry_run or args.seed:
        _, failed = run_cycle(
            config,
            token,
            chat_id,
            dry_run=args.dry_run,
            seed_backlog=args.seed,
        )
        if failed > 0:
            sys.exit(1)
        return

    print(f"Turkiye Indirim Botu basladi. Kontrol araligi: {interval} saniye.")
    while True:
        config = load_config()
        run_cycle(config, token, chat_id, dry_run=False)
        time.sleep(interval)


if __name__ == "__main__":
    main()
