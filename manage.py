from __future__ import annotations

import argparse
import asyncio
import datetime
import sys

from telegram import Bot

from broadcaster import broadcast_homework
from config import load_settings
from db import (
    VALID_WEEKDAYS,
    deactivate_recipient,
    get_all_homeworks,
    get_all_recipients,
    get_send_logs,
    init_db,
    set_homework,
    sync_homeworks_from_json,
    upsert_recipient,
)


def cmd_list(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)
    sync_homeworks_from_json(settings.db_path, settings.homeworks_file)

    homeworks = get_all_homeworks(settings.db_path)
    print("=== UYGA VAZIFALAR ===")
    for day in VALID_WEEKDAYS:
        print(f"\n[{day.upper()}]")
        print(homeworks.get(day) or "(kiritilmagan)")

    recipients = get_all_recipients(settings.db_path)
    print(f"\n=== QABUL QILUVCHILAR ({len(recipients)}) ===")
    if not recipients:
        print("(hali hech kim ulanmagan)")
    for r in recipients:
        status = "FAOL" if r["is_active"] else "O'CHIRILGAN"
        label = r["title"] or r["username"] or "-"
        print(f"- {r['chat_id']} | {r['chat_type']} | {label} | {status}")
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)

    if args.text:
        formatted = set_homework(
            settings.db_path,
            args.weekday,
            text=args.text,
            json_path=settings.homeworks_file,
        )
    else:
        formatted = set_homework(
            settings.db_path,
            args.weekday,
            items=args.items,
            json_path=settings.homeworks_file,
        )

    print(f"{args.weekday} uchun uyga vazifa saqlandi:\n\n{formatted}")
    return 0


def cmd_clear(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    init_db(settings.db_path)
    set_homework(settings.db_path, args.weekday, items=[], json_path=settings.homeworks_file)
    print(f"{args.weekday} uchun uyga vazifa tozalandi.")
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


async def _run_send_now(weekday: str, force: bool) -> int:
    settings = load_settings(require_token=True)
    init_db(settings.db_path)
    now = datetime.datetime.now(settings.timezone)

    async with Bot(token=settings.bot_token) as bot:
        result = await broadcast_homework(
            bot=bot,
            db_path=settings.db_path,
            weekday=weekday,
            now=now,
            force=force,
            homeworks_file=settings.homeworks_file,
        )

    if result.skipped_reason == "no_homework":
        print(f"{weekday} uchun uyga vazifa kiritilmagan.")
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
    return asyncio.run(_run_send_now(args.weekday, args.force))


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

    sub.add_parser("list", help="Uyga vazifalar va ro'yxatdagi chatlarni ko'rish")

    p_set = sub.add_parser("set", help="Belgilangan kun uchun uyga vazifa kiritish")
    p_set.add_argument("weekday", choices=VALID_WEEKDAYS)
    p_set.add_argument("items", nargs="*", help="Vazifa bandlari (har biri alohida argument)")
    p_set.add_argument("--text", help="To'liq matn ko'rinishida kiritish")

    p_clear = sub.add_parser("clear", help="Belgilangan kun vazifasini tozalash")
    p_clear.add_argument("weekday", choices=VALID_WEEKDAYS)

    p_add = sub.add_parser("add-chat", help="Guruh yoki foydalanuvchi chat_id sini qo'shish")
    p_add.add_argument("chat_id", type=int)
    p_add.add_argument("--type", default="group", choices=["private", "group", "supergroup"])
    p_add.add_argument("--title", default=None)

    p_rem = sub.add_parser("remove-chat", help="Chatni faolsizlantirish")
    p_rem.add_argument("chat_id", type=int)

    p_send = sub.add_parser("send-now", help="Hozirning o'zida barcha faol chatlarga yuborish")
    p_send.add_argument("weekday", choices=VALID_WEEKDAYS)
    p_send.add_argument("--force", action="store_true", help="Bugun yuborilgan bo'lsa ham qayta yuborish")

    p_logs = sub.add_parser("logs", help="Oxirgi yuborishlar tarixini ko'rish")
    p_logs.add_argument("--limit", type=int, default=30)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "set" and not args.text and not args.items:
        parser.error("'set' uchun kamida bitta band yoki --text bering.")

    handlers = {
        "list": cmd_list,
        "set": cmd_set,
        "clear": cmd_clear,
        "add-chat": cmd_add_chat,
        "remove-chat": cmd_remove_chat,
        "send-now": cmd_send_now,
        "logs": cmd_logs,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
