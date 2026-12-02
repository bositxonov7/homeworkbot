from __future__ import annotations

import asyncio
import datetime
import json
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from telegram import Chat, ChatMember
from telegram.error import Forbidden

from bot import (
    build_application,
    homework_command,
    start_command,
    status_command,
    stop_command,
    track_my_chat_member,
)
from broadcaster import broadcast_homework
from config import Settings
from db import get_active_recipients, init_db, upsert_recipient
from health import start_health_server
from homework_schedule import get_lesson_for_date, get_upcoming_lessons


def _make_settings(tmp_path: Path, overrides: dict | None = None) -> Settings:
    hw_file = tmp_path / "homeworks.json"
    hw_file.write_text(
        json.dumps(
            {
                "schedule": {
                    "start_date": "2026-12-02",
                    "weekdays": [0, 2, 4],
                    "vocab_start": 19,
                    "vocab_step": 2,
                    "reading_start": 36,
                    "reading_step": 4,
                    "grammar": "revision",
                    "title": "Homework",
                },
                "overrides": overrides or {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return Settings(
        bot_token="123456:TEST_TOKEN",
        timezone_name="Asia/Tashkent",
        timezone=ZoneInfo("Asia/Tashkent"),
        send_hour=12,
        send_minute=0,
        db_path=tmp_path / "test.db",
        homeworks_file=hw_file,
    )


def test_automatic_mwf_progression_and_non_lesson_days(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    before_start = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 1))
    wed = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 2))
    thu = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 3))
    fri = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 4))
    next_mon = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 7))
    next_wed = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 9))

    assert before_start is None
    assert thu is None
    assert wed is not None and wed.content == (
        "Homework\n\n"
        "• Vocabulary: 19-20 unitlar\n"
        "• Reading: 36-37-38-39 betlar\n"
        "• Grammar: revision"
    )
    assert fri is not None and fri.content == (
        "Homework\n\n"
        "• Vocabulary: 21-22 unitlar\n"
        "• Reading: 40-41-42-43 betlar\n"
        "• Grammar: revision"
    )
    assert next_mon is not None and next_mon.content == (
        "Homework\n\n"
        "• Vocabulary: 23-24 unitlar\n"
        "• Reading: 44-45-46-47 betlar\n"
        "• Grammar: revision"
    )
    assert next_wed is not None and next_wed.content == (
        "Homework\n\n"
        "• Vocabulary: 25-26 unitlar\n"
        "• Reading: 48-49-50-51 betlar\n"
        "• Grammar: revision"
    )


def test_date_override_replaces_single_day_without_breaking_progression(tmp_path: Path) -> None:
    settings = _make_settings(
        tmp_path,
        overrides={"2026-12-04": {"title": "Homework", "items": ["Mock Exam preparation"]}},
    )

    wed = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 2))
    fri = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 4))
    mon = get_lesson_for_date(settings.homeworks_file, datetime.date(2026, 12, 7))

    assert wed is not None and wed.is_override is False
    assert "Vocabulary: 19-20 unitlar" in wed.content
    assert fri is not None and fri.is_override is True
    assert "Mock Exam preparation" in fri.content
    assert mon is not None and mon.is_override is False
    assert "Vocabulary: 23-24 unitlar" in mon.content

    upcoming = get_upcoming_lessons(settings.homeworks_file, datetime.date(2026, 12, 2), count=4)
    assert [u.target_date.isoformat() for u in upcoming] == [
        "2026-12-02",
        "2026-12-04",
        "2026-12-07",
        "2026-12-09",
    ]


def test_broadcast_sends_deduplicates_and_deactivates_forbidden(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.db_path)

    upsert_recipient(settings.db_path, -100111, "supergroup", title="Test Group")
    upsert_recipient(settings.db_path, 222, "private", title="Ali")
    upsert_recipient(settings.db_path, 333, "private", title="Blocked User")

    sent_messages: list[tuple[int, str]] = []

    class FakeBot:
        async def send_message(self, chat_id: int, text: str) -> None:
            if chat_id == 333:
                raise Forbidden("Forbidden: bot was blocked by the user")
            sent_messages.append((chat_id, text))

    wed_noon = datetime.datetime(2026, 12, 2, 12, 0, tzinfo=settings.timezone)
    res1 = asyncio.run(
        broadcast_homework(
            FakeBot(),
            settings.db_path,
            settings.homeworks_file,
            wed_noon,
            send_delay_seconds=0,
        )
    )

    assert res1.sent == 2
    assert res1.failed == 1
    assert res1.skipped_already_sent == 0
    assert [cid for cid, _ in sent_messages] == [-100111, 222]
    assert "Vocabulary: 19-20 unitlar" in sent_messages[0][1]
    assert "Reading: 36-37-38-39 betlar" in sent_messages[0][1]

    # Blocked user deactivated
    active_ids = [r["chat_id"] for r in get_active_recipients(settings.db_path)]
    assert active_ids == [-100111, 222]

    # Duplicate send on same date skipped
    sent_messages.clear()
    res2 = asyncio.run(
        broadcast_homework(
            FakeBot(),
            settings.db_path,
            settings.homeworks_file,
            wed_noon,
            send_delay_seconds=0,
        )
    )
    assert res2.sent == 0
    assert res2.skipped_already_sent == 2
    assert sent_messages == []

    # Non-lesson day (Tuesday) skips cleanly
    tue_noon = datetime.datetime(2026, 12, 1, 12, 0, tzinfo=settings.timezone)
    res3 = asyncio.run(
        broadcast_homework(
            FakeBot(),
            settings.db_path,
            settings.homeworks_file,
            tue_noon,
            send_delay_seconds=0,
        )
    )
    assert res3.skipped_reason == "no_lesson"


def test_handlers_and_chat_member_tracking(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.db_path)

    context = SimpleNamespace(
        application=SimpleNamespace(bot_data={"settings": settings}),
        bot=SimpleNamespace(send_message=AsyncMock()),
    )

    # /start from private user
    reply_mock = AsyncMock()
    start_update = SimpleNamespace(
        effective_chat=SimpleNamespace(
            id=999, type=Chat.PRIVATE, title=None, full_name="Vali", username="vali_dev"
        ),
        effective_message=SimpleNamespace(reply_text=reply_mock),
    )
    asyncio.run(start_command(start_update, context))
    assert [r["chat_id"] for r in get_active_recipients(settings.db_path)] == [999]
    reply_mock.assert_awaited_once()

    # /homework returns a valid formatted lesson
    hw_reply = AsyncMock()
    hw_update = SimpleNamespace(
        effective_chat=start_update.effective_chat,
        effective_message=SimpleNamespace(reply_text=hw_reply),
    )
    asyncio.run(homework_command(hw_update, context))
    hw_text = hw_reply.await_args.args[0]
    assert "Homework" in hw_text
    assert "Vocabulary:" in hw_text
    assert "Grammar: revision" in hw_text

    # /status returns full progression schedule
    status_reply = AsyncMock()
    status_update = SimpleNamespace(
        effective_chat=start_update.effective_chat,
        effective_message=SimpleNamespace(reply_text=status_reply),
    )
    asyncio.run(status_command(status_update, context))
    status_text = status_reply.await_args.args[0]
    assert "Dushanba, Chorshanba, Juma" in status_text
    assert "12:00" in status_text
    assert "Vocabulary +2 unit" in status_text
    assert "Reading +4 bet" in status_text

    # Added to a group via my_chat_member
    added_update = SimpleNamespace(
        my_chat_member=SimpleNamespace(
            chat=SimpleNamespace(
                id=-100555, type=Chat.SUPERGROUP, title="English Group", full_name=None, username=None
            ),
            new_chat_member=SimpleNamespace(status=ChatMember.MEMBER, is_member=True),
        )
    )
    asyncio.run(track_my_chat_member(added_update, context))
    assert {r["chat_id"] for r in get_active_recipients(settings.db_path)} == {999, -100555}
    context.bot.send_message.assert_awaited_once()

    # /stop from user
    stop_reply = AsyncMock()
    stop_update = SimpleNamespace(
        effective_chat=start_update.effective_chat,
        effective_message=SimpleNamespace(reply_text=stop_reply),
    )
    asyncio.run(stop_command(stop_update, context))
    assert [r["chat_id"] for r in get_active_recipients(settings.db_path)] == [-100555]

    # Kicked from group via my_chat_member
    kicked_update = SimpleNamespace(
        my_chat_member=SimpleNamespace(
            chat=added_update.my_chat_member.chat,
            new_chat_member=SimpleNamespace(status=ChatMember.BANNED, is_member=False),
        )
    )
    asyncio.run(track_my_chat_member(kicked_update, context))
    assert get_active_recipients(settings.db_path) == []


def test_build_application_schedules_mwf_noon_tashkent(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = build_application(settings)

    jobs = app.job_queue.get_jobs_by_name("mwf_homework_broadcast")
    assert len(jobs) == 1
    trigger_fields = {f.name: str(f) for f in jobs[0].job.trigger.fields}
    assert trigger_fields["day_of_week"] == "mon,wed,fri"
    assert trigger_fields["hour"] == "12"
    assert trigger_fields["minute"] == "0"
    assert str(jobs[0].job.trigger.timezone) == "Asia/Tashkent"


def test_health_server_responds_to_get_and_head() -> None:
    server = start_health_server(0)
    try:
        port = server.server_address[1]
        url = f"http://127.0.0.1:{port}/"
        with urllib.request.urlopen(url, timeout=3) as resp:
            assert resp.status == 200
            assert b"OK - Homework Bot is running!" in resp.read()

        head_req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(head_req, timeout=3) as resp:
            assert resp.status == 200
    finally:
        server.shutdown()
        server.server_close()
