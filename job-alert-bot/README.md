# Job Alert Bot (PC + Android Termux)

## 1. PC Kurulumu
```powershell
cd "C:\Users\YUSUF CIFCI\job-alert-bot"
pip install -r requirements.txt
copy .env.example .env
```
`.env` içine `TELEGRAM_BOT_TOKEN` yazın. Ardından Telegram'dan botunuza `/start` gönderin ve Chat ID'nizi öğrenin:
```powershell
python bot.py --get-chat-id
```
Çıkan `CHAT_ID` değerini `.env` içine yazıp test edin:
```powershell
python bot.py --test-telegram
python bot.py --once
```
Sürekli çalıştırmak için:
```powershell
python bot.py
```

## 2. Android Termux'a Aktarma
`job-alert-bot` klasörünü (`.env`, `config.json`, `seen_jobs.db` dahil) telefonunuza kopyalayın (USB, Google Drive veya `scp` ile), ardından Termux'ta:
```bash
pkg update && pkg install python -y
cd ~/job-alert-bot
pip install -r requirements.txt
termux-wake-lock
python bot.py
```
> Android Ayarlar -> Uygulamalar -> Termux -> Pil -> **Kısıtlanmamış** yapmanız önerilir.
