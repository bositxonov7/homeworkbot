# Uyga Vazifa Bot (Homework Bot)

Dushanba, Chorshanba va Juma kunlari soat **12:00** (`Asia/Tashkent`) da uyga vazifalar ro'yxatini guruhlarga va obuna bo'lgan foydalanuvchilarga avtomatik yuboruvchi Telegram bot.

## Loyiha tuzilmasi
- `bot.py` — Telegram bot va avtomatik jadval (`JobQueue`)
- `health.py` — Render / `cron-job.org` uchun HTTP healthcheck server (`PORT`)
- `db.py` — SQLite ma'lumotlar bazasi va `homeworks.json` sinxronizatsiyasi
- `broadcaster.py` — guruh va foydalanuvchilarga xabar tarqatish mantiqi
- `manage.py` — terminal orqali uyga vazifalarni va chatlarni boshqarish CLI
- `homeworks.json` — Dushanba / Chorshanba / Juma kunlari uchun uyga vazifalar ro'yxati
- `run_bot.sh` — 24/7 qayta ishga tushirish skripti (`flock` bilan)
- `Dockerfile`, `render.yaml`, `homework-bot.service` — server/cloud deploy fayllari

## 1. Lokal / VPS serverda 24/7 + Cron bilan ishlatish
```bash
chmod +x /home/kali/.gemini/antigravity/scratch/homework_bot/run_bot.sh
```
`crontab -e` ichiga qo'shing (kompyuter/server yonganda va har 5 daqiqada tekshirib turish uchun):
```cron
@reboot /home/kali/.gemini/antigravity/scratch/homework_bot/run_bot.sh
*/5 * * * * /home/kali/.gemini/antigravity/scratch/homework_bot/run_bot.sh
```
(`flock` tufayli bot allaqachon ishlayotgan bo'lsa, ikkinchi nusxasi ochilmaydi.)

## 2. Render.com + cron-job.org orqali 24/7 ishlatish
1. Loyihani GitHub reposiga yuklang (`render.yaml` va `Dockerfile` tayyor).
2. Render.com da **New Web Service** yarating va Environment Variable sifatida `BOT_TOKEN` ni kiriting (ixtiyoriy: `RENDER_EXTERNAL_URL`).
3. Render bergan URL manzilini (masalan `https://homework-bot-xxxx.onrender.com/`) [cron-job.org](https://cron-job.org) da har 5 daqiqalik HTTP `GET` cronjob ga ulang.

## 3. Shu yerdan boshqarish (`manage.py`)
```bash
# Ro'yxat va ulangan chatlarni ko'rish
./venv/bin/python manage.py list

# Chorshanba yoki Juma uchun vazifa kiritish
./venv/bin/python manage.py set wednesday "Vocabulary: 21-22 unitlar" "Reading: 36-38 betlar"

# Hozirning o'zida Dushanba vazifasini tarqatish
./venv/bin/python manage.py send-now monday
```
