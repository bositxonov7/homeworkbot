from __future__ import annotations

import datetime
import logging
import os
from typing import Any

from telegram import BotCommand, Chat, ChatMember, Update
from telegram.ext import (
    Application,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from broadcaster import broadcast_homework
from config import Settings, load_settings
from health import start_health_server
from db import (
    PYTHON_WEEKDAY_TO_NAME,
    VALID_WEEKDAYS,
    WEEKDAY_LABELS_UZ,
    deactivate_recipient,
    get_all_homeworks,
    get_relevant_homework,
    init_db,
    sync_homeworks_from_json,
    upsert_recipient,
)

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# python-telegram-bot JobQueue uses 0=Sunday, 1=Monday, ..., 6=Saturday
PTB_MWF_DAYS: tuple[int, ...] = (1, 3, 5)


def _get_settings(context: ContextTypes.DEFAULT_TYPE) -> Settings:
    return context.application.bot_data["settings"]


def _extract_chat_label(chat: Chat) -> tuple[str | None, str | None]:
    title = chat.title or chat.full_name or None
    username = chat.username or None
    return title, username


def _register_chat(settings: Settings, chat: Chat) -> None:
    title, username = _extract_chat_label(chat)
    upsert_recipient(
        db_path=settings.db_path,
        chat_id=chat.id,
        chat_type=chat.type,
        title=title,
        username=username,
        is_active=True,
    )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Register the user or group and confirm homework notifications."""
    chat = update.effective_chat
    message = update.effective_message
    if chat is None or message is None:
        return

    settings = _get_settings(context)
    _register_chat(settings, chat)

    schedule_text = f"{settings.send_hour:02d}:{settings.send_minute:02d}"
    if chat.type == Chat.PRIVATE:
        await message.reply_text(
            "Assalomu alaykum! Siz uyga vazifalar ro'yxatiga muvaffaqiyatli obuna bo'ldingiz.\n\n"
            f"Bot Dushanba, Chorshanba va Juma kunlari soat {schedule_text} da uyga vazifani yuboradi.\n\n"
            "Buyruqlar:\n"
            "/homework — joriy uyga vazifani ko'rish\n"
            "/status — barcha dars jadvalini ko'rish\n"
            "/stop — obunani bekor qilish"
        )
    else:
        await message.reply_text(
            f"Guruh muvaffaqiyatli ro'yxatga olindi! Dushanba, Chorshanba va Juma kunlari "
            f"soat {schedule_text} da uyga vazifalar shu guruhga yuboriladi.\n\n"
            "Joriy vazifa: /homework\n"
            "Barcha jadval: /status"
        )


async def stop_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Unsubscribe the user or group from scheduled homework broadcasts."""
    chat = update.effective_chat
    message = update.effective_message
    if chat is None or message is None:
        return

    settings = _get_settings(context)
    deactivate_recipient(settings.db_path, chat.id)
    await message.reply_text(
        "Obuna bekor qilindi. Qayta ulanish uchun /start buyrug'ini yuboring."
    )


async def homework_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Register chat if needed and reply with the current homework."""
    chat = update.effective_chat
    message = update.effective_message
    if chat is None or message is None:
        return

    settings = _get_settings(context)
    _register_chat(settings, chat)
    sync_homeworks_from_json(settings.db_path, settings.homeworks_file)

    now = datetime.datetime.now(settings.timezone)
    relevant = get_relevant_homework(settings.db_path, now)
    if relevant is None:
        await message.reply_text("Hozircha uyga vazifa ro'yxati kiritilmagan.")
        return

    weekday, content = relevant
    today_name = PYTHON_WEEKDAY_TO_NAME.get(now.weekday())
    if weekday == today_name:
        await message.reply_text(content)
    else:
        day_label = WEEKDAY_LABELS_UZ.get(weekday, weekday)
        await message.reply_text(f"({day_label} uchun)\n\n{content}")


def _strip_homework_header(content: str) -> str:
    lines = content.strip().splitlines()
    if lines and lines[0].strip().lower() == "homework":
        return "\n".join(lines[1:]).strip()
    return content.strip()


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show the full Mon/Wed/Fri schedule and all configured homeworks."""
    chat = update.effective_chat
    message = update.effective_message
    if chat is None or message is None:
        return

    settings = _get_settings(context)
    _register_chat(settings, chat)
    sync_homeworks_from_json(settings.db_path, settings.homeworks_file)
    all_hw = get_all_homeworks(settings.db_path)

    schedule_time = f"{settings.send_hour:02d}:{settings.send_minute:02d}"
    sections = [
        "📅 Dars va uyga vazifalar jadvali",
        f"⏰ Yuborish vaqti: Dushanba, Chorshanba, Juma — {schedule_time} ({settings.timezone_name})",
    ]
    for day in VALID_WEEKDAYS:
        day_label = WEEKDAY_LABELS_UZ.get(day, day.title())
        raw = all_hw.get(day)
        body = _strip_homework_header(raw) if raw else "(kiritilmagan)"
        sections.append(f"\n📌 {day_label}:\n{body}")

    await message.reply_text("\n".join(sections))


async def track_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Auto-register or deactivate groups/users when bot membership changes."""
    member_update = update.my_chat_member
    if member_update is None:
        return

    settings = _get_settings(context)
    chat = member_update.chat
    new_member = member_update.new_chat_member
    status = new_member.status

    is_member_now = status in (
        ChatMember.MEMBER,
        ChatMember.ADMINISTRATOR,
        ChatMember.OWNER,
    ) or (status == ChatMember.RESTRICTED and bool(getattr(new_member, "is_member", False)))

    if is_member_now:
        _register_chat(settings, chat)
        logger.info("Registered chat via my_chat_member: %s (%s)", chat.id, chat.type)
        if chat.type in (Chat.GROUP, Chat.SUPERGROUP):
            try:
                await context.bot.send_message(
                    chat_id=chat.id,
                    text=(
                        "Salom! Ushbu guruh uyga vazifalar ro'yxatiga avtomatik ulandi. "
                        f"Dushanba, Chorshanba va Juma kunlari soat "
                        f"{settings.send_hour:02d}:{settings.send_minute:02d} da vazifalar yuboriladi."
                    ),
                )
            except Exception as exc:
                logger.warning("Could not send greeting to group %s: %s", chat.id, exc)
    elif status in (ChatMember.LEFT, ChatMember.BANNED):
        deactivate_recipient(settings.db_path, chat.id)
        logger.info("Deactivated chat via my_chat_member (%s): %s", status, chat.id)


async def handle_group_migration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Update chat_id when a basic group upgrades to a supergroup."""
    message = update.effective_message
    if message is None or not message.migrate_to_chat_id:
        return

    settings = _get_settings(context)
    old_chat_id = message.chat_id
    new_chat_id = message.migrate_to_chat_id
    deactivate_recipient(settings.db_path, old_chat_id)
    upsert_recipient(
        db_path=settings.db_path,
        chat_id=new_chat_id,
        chat_type=Chat.SUPERGROUP,
        title=message.chat.title if message.chat else None,
        username=message.chat.username if message.chat else None,
        is_active=True,
    )
    logger.info("Migrated group chat_id %s -> %s", old_chat_id, new_chat_id)


async def scheduled_homework_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Run on Mon/Wed/Fri at the configured hour/minute to broadcast homework."""
    settings = _get_settings(context)
    now = datetime.datetime.now(settings.timezone)
    weekday = PYTHON_WEEKDAY_TO_NAME.get(now.weekday())
    if weekday is None:
        logger.warning("Scheduled job triggered on unexpected weekday=%s", now.weekday())
        return

    await broadcast_homework(
        bot=context.bot,
        db_path=settings.db_path,
        weekday=weekday,
        now=now,
        homeworks_file=settings.homeworks_file,
    )


async def post_init(application: Application[Any, Any, Any, Any, Any, Any]) -> None:
    """Configure Telegram bot commands menu on startup."""
    commands = [
        BotCommand("start", "Uyga vazifalarga obuna bo'lish"),
        BotCommand("homework", "Joriy uyga vazifani ko'rish"),
        BotCommand("vazifa", "Joriy uyga vazifani ko'rish"),
        BotCommand("status", "Barcha dars jadvalini ko'rish"),
        BotCommand("stop", "Obunani bekor qilish"),
    ]
    await application.bot.set_my_commands(commands)


def build_application(settings: Settings) -> Application[Any, Any, Any, Any, Any, Any]:
    """Initialize DB, sync homeworks, and construct the configured Application."""
    init_db(settings.db_path)
    sync_homeworks_from_json(settings.db_path, settings.homeworks_file)

    application = Application.builder().token(settings.bot_token).post_init(post_init).build()
    application.bot_data["settings"] = settings

    application.add_handler(CommandHandler(["start", "register"], start_command))
    application.add_handler(CommandHandler("stop", stop_command))
    application.add_handler(CommandHandler(["homework", "vazifa"], homework_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(
        ChatMemberHandler(track_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER)
    )
    application.add_handler(MessageHandler(filters.StatusUpdate.MIGRATE, handle_group_migration))

    if application.job_queue is None:
        raise RuntimeError(
            "JobQueue mavjud emas. 'python-telegram-bot[job-queue]' o'rnatilganini tekshiring."
        )

    send_time = datetime.time(
        hour=settings.send_hour,
        minute=settings.send_minute,
        second=0,
        tzinfo=settings.timezone,
    )
    application.job_queue.run_daily(
        scheduled_homework_job,
        time=send_time,
        days=PTB_MWF_DAYS,
        name="mwf_homework_broadcast",
    )
    return application


def main() -> None:
    """Run the Telegram homework bot."""
    settings = load_settings(require_token=True)

    port_env = os.getenv("PORT", "").strip()
    if port_env:
        self_ping_url = os.getenv("RENDER_EXTERNAL_URL", "").strip() or None
        start_health_server(int(port_env), self_ping_url=self_ping_url)

    application = build_application(settings)
    logger.info(
        "Homework bot ishga tushdi. Jadval: Du/Chor/Ju %02d:%02d (%s)",
        settings.send_hour,
        settings.send_minute,
        settings.timezone_name,
    )
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
