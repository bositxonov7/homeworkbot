# Uyga Vazifa Bot (Homework Bot)

Dushanba, Chorshanba va Juma kunlari soat **12:00** (`Asia/Tashkent`) da uyga vazifalar ro'yxatini guruhlarga va obuna bo'lgan foydalanuvchilarga avtomatik yuboruvchi Telegram bot.

## Avtomatik dars tartibi (`homeworks.json`)
- **Dushanba (`2026-11-30`):** Vocabulary `19-20 unitlar`, Reading `36-37-38-39 betlar`, Grammar `revision`
- **Chorshanba (`2026-12-02`):** Vocabulary `21-22 unitlar`, Reading `40-41-42-43 betlar`, Grammar `revision`
- **Juma (`2026-12-04`):** Vocabulary `23-24 unitlar`, Reading `44-45-46-47 betlar`, Grammar `revision`
- Har keyingi dars kunida **Vocabulary +2 unit**, **Reading +4 bet**, **Grammar: revision** avtomatik oshib boradi.

## Bot buyruqlari
- `/start` — obuna bo'lish (shaxsiy chat yoki guruh)
- `/homework` (`/vazifa`) — bugungi yoki keyingi dars vazifasini ko'rish
- `/status` — dars jadvali va keyingi 6 ta dars vazifasini ko'rish
- `/stop` — obunani bekor qilish

## Loyiha tuzilmasi
- `bot.py` — Telegram bot va avtomatik jadval (`JobQueue`)
- `homework_schedule.py` — avtomatik Vocabulary/Reading/Grammar progressiyasi
- `health.py` — Render / `cron-job.org` uchun HTTP healthcheck server (`PORT`)
- `db.py` — SQLite ma'lumotlar bazasi (`recipients`, `send_logs`)
- `broadcaster.py` — guruh va foydalanuvchilarga xabar tarqatish mantiqi
- `manage.py` — terminal orqali jadval va chatlarni boshqarish CLI
- `homeworks.json` — boshlang'ich sana, qadamlar va maxsus sanalar (`overrides`)

## Render.com + cron-job.org orqali 24/7 ishlatish
1. Loyihani GitHub reposiga yuklang (`render.yaml` va `Dockerfile` tayyor).
2. Render.com da **New Web Service** yarating va Environment Variable sifatida `BOT_TOKEN` ni kiriting.
3. Render bergan URL manzilini [cron-job.org](https://cron-job.org) da har 5 daqiqalik HTTP `GET` cronjob ga ulang.
