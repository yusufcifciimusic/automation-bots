# YT Niş & Otomasyon Telegram Botu

YouTube otomasyon (faceless) kanalları için güncel trendleri, yüksek RPM'li niş konuları ve video fikirlerini toplayıp Telegram'a gönderen araştırma botu.

## Kurulum

1. `.env.example` dosyasını `.env` olarak kopyalayın.
2. `@BotFather`'dan aldığınız bot token'ını `TELEGRAM_BOT_TOKEN` alanına yazın.
3. Botu Telegram'daki **"yt niş"** grubuna/kanalına ekleyip bir mesaj yazın, ardından Chat ID'yi öğrenmek için:
   ```powershell
   py bot.py --get-chat-id
   ```
4. Bulunan ID'yi `.env` içindeki `TELEGRAM_CHAT_ID` alanına yazın ve test edin:
   ```powershell
   py bot.py --test-telegram
   ```

## Çalıştırma

- **Sürekli çalıştırma (30 dakikada bir):** `py bot.py`
- **Tek seferlik çalıştırma:** `py bot.py --once`
- **Telegram'a göndermeden test:** `py bot.py --dry-run`
