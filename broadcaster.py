from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from telegram.error import Forbidden, RetryAfter, TelegramError

from db import (
    deactivate_recipient,
    get_active_recipients,
    get_homework,
    log_send,
    sync_homeworks_from_json,
    was_sent_for_date,
)

logger = logging.getLogger(__name__)


class MessageSender(Protocol):
    """Minimal protocol satisfied by telegram.Bot and test doubles."""

    async def send_message(self, chat_id: int, text: str) -> object: ...


@dataclass(frozen=True)
class BroadcastResult:
    """Summary of a homework broadcast run."""

    weekday: str
    sent_date: str
    total_recipients: int
    sent: int
    failed: int
    skipped_already_sent: int
    skipped_reason: str | None = None


async def _send_with_retry(bot: MessageSender, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except RetryAfter as exc:
        wait_seconds = float(exc.retry_after) + 0.5
        logger.warning("Rate limit for chat %s, waiting %.1fs", chat_id, wait_seconds)
        await asyncio.sleep(wait_seconds)
        await bot.send_message(chat_id=chat_id, text=text)


async def broadcast_homework(
    bot: MessageSender,
    db_path: Path,
    weekday: str,
    now: datetime,
    *,
    force: bool = False,
    homeworks_file: Path | None = None,
    send_delay_seconds: float = 0.05,
) -> BroadcastResult:
    """Send the scheduled weekday homework to all active groups and users."""
    if homeworks_file is not None:
        sync_homeworks_from_json(db_path, homeworks_file)

    sent_date = now.date().isoformat()
    content = get_homework(db_path, weekday)
    if not content:
        logger.info("No homework configured for weekday=%s; skipping broadcast.", weekday)
        return BroadcastResult(
            weekday=weekday,
            sent_date=sent_date,
            total_recipients=0,
            sent=0,
            failed=0,
            skipped_already_sent=0,
            skipped_reason="no_homework",
        )

    recipients = get_active_recipients(db_path)
    if not recipients:
        logger.info("No active recipients registered; skipping broadcast.")
        return BroadcastResult(
            weekday=weekday,
            sent_date=sent_date,
            total_recipients=0,
            sent=0,
            failed=0,
            skipped_already_sent=0,
            skipped_reason="no_recipients",
        )

    sent_count = 0
    failed_count = 0
    skipped_count = 0

    for recipient in recipients:
        chat_id = int(recipient["chat_id"])
        if not force and was_sent_for_date(db_path, sent_date, weekday, chat_id):
            skipped_count += 1
            continue

        try:
            await _send_with_retry(bot, chat_id, content)
            log_send(db_path, sent_date, weekday, chat_id, "sent")
            sent_count += 1
        except Forbidden as exc:
            logger.warning("Bot blocked/removed from chat %s (%s); deactivating.", chat_id, exc)
            deactivate_recipient(db_path, chat_id)
            log_send(db_path, sent_date, weekday, chat_id, "failed", str(exc))
            failed_count += 1
        except TelegramError as exc:
            logger.error("Failed sending homework to chat %s: %s", chat_id, exc)
            log_send(db_path, sent_date, weekday, chat_id, "failed", str(exc))
            failed_count += 1

        if send_delay_seconds > 0:
            await asyncio.sleep(send_delay_seconds)

    logger.info(
        "Broadcast finished weekday=%s date=%s sent=%d failed=%d skipped=%d",
        weekday,
        sent_date,
        sent_count,
        failed_count,
        skipped_count,
    )
    return BroadcastResult(
        weekday=weekday,
        sent_date=sent_date,
        total_recipients=len(recipients),
        sent=sent_count,
        failed=failed_count,
        skipped_already_sent=skipped_count,
    )
