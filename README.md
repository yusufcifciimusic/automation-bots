# Automation Bots

7/24 çalışan Telegram otomasyon botları (GitHub Actions ile PC kapalıyken bile çalışır):

- `job-alert-bot/` — Game Audio & Audio iş ilanları botu (her 5 dakikada bir)
- `yt-niche-bot/` — X (Twitter) kanıtlı YouTube otomasyon & niş konu botu (her 30 dakikada bir)

## Gerekli GitHub Secrets

Repo **Settings → Secrets and variables → Actions** altında şu secret'ları tanımlayın:

- `TELEGRAM_BOT_TOKEN`
- `JOB_TELEGRAM_CHAT_ID`
- `YT_TELEGRAM_CHAT_ID`
- `GMAIL_ADDRESS` *(opsiyonel)*
- `GMAIL_APP_PASSWORD` *(opsiyonel)*
