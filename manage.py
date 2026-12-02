from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import sys

from telegram import Bot

from broadcaster import broadcast_homework
from config import load_settings
from db import (
    deactivate_recipient,
    get_all_recipients,
    get_send_logs,
    init_db,
    upsert_recipient,
)
from homework_schedule import (
    get_upcoming_lessons,
    load_schedule_and_overrides,
    strip_homework_header,
)


def cmd_list(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)

    today = datetime.datetime.now(settings.timezone).date()
    config, overrides = load_schedule_and_overrides(settings.homeworks_file)
    upcoming = get_upcoming_lessons(settings.homeworks_file, config.start_date, count=6)

    print("=== JADVAL SOZLAMASI ===")
    print(
        f"Boshlanish: {config.start_date} | Vocabulary: {config.vocab_start} (+{config.vocab_step}) | "
        f"Reading: {config.reading_start} (+{config.reading_step}) | Grammar: {config.grammar}"
    )
    print(f"\n=== KEYINGI DARSLAR (bugun: {today}) ===")
    for lesson in upcoming:
        tag = " [OVERRIDE]" if lesson.is_override else ""
        body = strip_homework_header(lesson.content).replace("\n", " | ")
        print(f"- {lesson.target_date} ({lesson.weekday_uz}){tag}: {body}")

    if overrides:
        print(f"\n=== MAXSUS O'ZGARTIRISHLAR ({len(overrides)}) ===")
        for dt_str in sorted(overrides):
            print(f"- {dt_str}: {overrides[dt_str]}")

    recipients = get_all_recipients(settings.db_path)
    print(f"\n=== QABUL QILUVCHILAR ({len(recipients)}) ===")
    if not recipients:
        print("(hali hech kim ulanmagan)")
    for r in recipients:
        status = "FAOL" if r["is_active"] else "O'CHIRILGAN"
        label = r["title"] or r["username"] or "-"
        print(f"- {r['chat_id']} | {r['chat_type']} | {label} | {status}")
    return 0


def cmd_set_override(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    datetime.date.fromisoformat(args.date)
    raw = json.loads(settings.homeworks_file.read_text(encoding="utf-8"))
    overrides = raw.setdefault("overrides", {})
    if args.text:
        overrides[args.date] = {"title": "Homework", "text": args.text}
    else:
        overrides[args.date] = {"title": "Homework", "items": args.items}
    settings.homeworks_file.write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{args.date} uchun maxsus uyga vazifa saqlandi.")
    return 0


def cmd_clear_override(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    raw = json.loads(settings.homeworks_file.read_text(encoding="utf-8"))
    overrides = raw.get("overrides", {})
    if args.date in overrides:
        del overrides[args.date]
        settings.homeworks_file.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{args.date} uchun maxsus o'zgartirish o'chirildi.")
    else:
        print(f"{args.date} uchun maxsus o'zgartirish topilmadi.")
    return 0


def cmd_add_chat(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)
    upsert_recipient(
        db_path=settings.db_path,
        chat_id=args.chat_id,
        chat_type=args.type,
        title=args.title,
        is_active=True,
    )
    print(f"Chat qo'shildi: {args.chat_id} ({args.type})")
    return 0


def cmd_remove_chat(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)
    deactivate_recipient(settings.db_path, args.chat_id)
    print(f"Chat o'chirildi: {args.chat_id}")
    return 0


async def _run_send_now(target_date_str: str | None, force: bool) -> int:
    settings = load_settings(require_token=True)
    init_db(settings.db_path)
    now = datetime.datetime.now(settings.timezone)
    if target_date_str:
        target_date = datetime.date.fromisoformat(target_date_str)
        now = datetime.datetime.combine(target_date, now.timetz())

    async with Bot(token=settings.bot_token) as bot:
        result = await broadcast_homework(
            bot=bot,
            db_path=settings.db_path,
            homeworks_file=settings.homeworks_file,
            now=now,
            force=force,
        )

    if result.skipped_reason == "no_lesson":
        print(f"{result.sent_date} ({result.weekday}) — dars kuni emas.")
        return 1
    if result.skipped_reason == "no_recipients":
        print("Hali faol guruh yoki foydalanuvchi ro'yxatga olinmagan.")
        return 1

    print(
        f"Yuborildi ({result.weekday}, {result.sent_date}): "
        f"muvaffaqiyatli={result.sent}, xato={result.failed}, "
        f"allaqachon_yuborilgan={result.skipped_already_sent}"
    )
    return 0


def cmd_send_now(args: argparse.Namespace) -> int:
    return asyncio.run(_run_send_now(args.date, args.force))


def cmd_logs(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)
    logs = get_send_logs(settings.db_path, limit=args.limit)
    if not logs:
        print("Hozircha yuborish jurnali bo'sh.")
        return 0
    for row in logs:
        err = f" | {row['error']}" if row["error"] else ""
        print(
            f"{row['sent_date']} | {row['weekday']} | chat={row['chat_id']} | "
            f"{row['status']}{err} ({row['sent_at']})"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Uyga vazifa botini boshqarish CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="Avtomatik jadval va ro'yxatdagi chatlarni ko'rish")

    p_set = sub.add_parser("set-override", help="Aniq bir sana uchun maxsus vazifa kiritish")
    p_set.add_argument("date", help="Sana (YYYY-MM-DD)")
    p_set.add_argument("items", nargs="*", help="Vazifa bandlari")
    p_set.add_argument("--text", help="To'liq matn ko'rinishida kiritish")

    p_clear = sub.add_parser("clear-override", help="Sana uchun maxsus o'zgartirishni o'chirish")
    p_clear.add_argument("date", help="Sana (YYYY-MM-DD)")

    p_add = sub.add_parser("add-chat", help="Guruh yoki foydalanuvchi chat_id sini qo'shish")
    p_add.add_argument("chat_id", type=int)
    p_add.add_argument("--type", default="group", choices=["private", "group", "supergroup"])
    p_add.add_argument("--title", default=None)

    p_rem = sub.add_parser("remove-chat", help="Chatni faolsizlantirish")
    p_rem.add_argument("chat_id", type=int)

    p_send = sub.add_parser("send-now", help="Hozirning o'zida barcha faol chatlarga yuborish")
    p_send.add_argument("--date", default=None, help="Ixtiyoriy sana (YYYY-MM-DD), sukut bo'yicha bugun")
    p_send.add_argument("--force", action="store_true", help="Bugun yuborilgan bo'lsa ham qayta yuborish")

    p_logs = sub.add_parser("logs", help="Oxirgi yuborishlar tarixini ko'rish")
    p_logs.add_argument("--limit", type=int, default=30)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "set-override" and not args.text and not args.items:
        parser.error("'set-override' uchun kamida bitta band yoki --text bering.")

    handlers = {
        "list": cmd_list,
        "set-override": cmd_set_override,
        "clear-override": cmd_clear_override,
        "add-chat": cmd_add_chat,
        "remove-chat": cmd_remove_chat,
        "send-now": cmd_send_now,
        "logs": cmd_logs,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
