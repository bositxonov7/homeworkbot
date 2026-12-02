from __future__ import annotations

import asyncio
import datetime
import json
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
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
from db import (
    get_active_recipients,
    get_homework,
    init_db,
    set_homework,
    sync_homeworks_from_json,
    upsert_recipient,
)
from health import start_health_server


def _make_settings(tmp_path: Path) -> Settings:
    hw_file = tmp_path / "homeworks.json"
    hw_file.write_text(
        json.dumps(
            {
                "monday": {
                    "title": "Homework",
                    "items": [
                        "Vocabulary: 19-20 unitlar",
                        "Reading: 36-37-38-39 betlar",
                        "Grammar: revision",
                    ],
                },
                "wednesday": {"title": "Homework", "items": []},
                "friday": {"title": "Homework", "items": []},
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


def test_sync_homeworks_and_monday_format(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.db_path)
    synced = sync_homeworks_from_json(settings.db_path, settings.homeworks_file)

    assert "monday" in synced
    assert "wednesday" not in synced
    assert "friday" not in synced

    monday_text = get_homework(settings.db_path, "monday")
    assert monday_text == (
        "Homework\n\n"
        "• Vocabulary: 19-20 unitlar\n"
        "• Reading: 36-37-38-39 betlar\n"
        "• Grammar: revision"
    )


def test_set_homework_updates_db_and_json(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.db_path)

    formatted = set_homework(
        settings.db_path,
        "wednesday",
        items=["Vocabulary: 21-22 unitlar", "Listening: Test 4"],
        json_path=settings.homeworks_file,
    )
    assert formatted.startswith("Homework\n\n")
    assert get_homework(settings.db_path, "wednesday") == formatted

    saved_json = json.loads(settings.homeworks_file.read_text(encoding="utf-8"))
    assert saved_json["wednesday"]["items"] == ["Vocabulary: 21-22 unitlar", "Listening: Test 4"]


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

    monday_noon = datetime.datetime(2026, 11, 30, 12, 0, tzinfo=settings.timezone)
    res1 = asyncio.run(
        broadcast_homework(
            FakeBot(),
            settings.db_path,
            "monday",
            monday_noon,
            homeworks_file=settings.homeworks_file,
            send_delay_seconds=0,
        )
    )

    assert res1.sent == 2
    assert res1.failed == 1
    assert res1.skipped_already_sent == 0
    assert [cid for cid, _ in sent_messages] == [-100111, 222]

    # Blocked user must be deactivated
    active_ids = [r["chat_id"] for r in get_active_recipients(settings.db_path)]
    assert active_ids == [-100111, 222]

    # Running again same day without force skips already-sent chats
    sent_messages.clear()
    res2 = asyncio.run(
        broadcast_homework(
            FakeBot(),
            settings.db_path,
            "monday",
            monday_noon,
            homeworks_file=settings.homeworks_file,
            send_delay_seconds=0,
        )
    )
    assert res2.sent == 0
    assert res2.skipped_already_sent == 2
    assert sent_messages == []

    # Empty Wednesday skips cleanly
    res3 = asyncio.run(
        broadcast_homework(
            FakeBot(),
            settings.db_path,
            "wednesday",
            monday_noon,
            homeworks_file=settings.homeworks_file,
            send_delay_seconds=0,
        )
    )
    assert res3.skipped_reason == "no_homework"


def test_handlers_and_chat_member_tracking(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.db_path)
    sync_homeworks_from_json(settings.db_path, settings.homeworks_file)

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

    # /homework returns homework
    hw_reply = AsyncMock()
    hw_update = SimpleNamespace(
        effective_chat=start_update.effective_chat,
        effective_message=SimpleNamespace(reply_text=hw_reply),
    )
    asyncio.run(homework_command(hw_update, context))
    hw_text = hw_reply.await_args.args[0]
    assert "Homework" in hw_text
    assert "Vocabulary: 19-20 unitlar" in hw_text

    # /status returns full schedule for Mon/Wed/Fri
    status_reply = AsyncMock()
    status_update = SimpleNamespace(
        effective_chat=start_update.effective_chat,
        effective_message=SimpleNamespace(reply_text=status_reply),
    )
    asyncio.run(status_command(status_update, context))
    status_text = status_reply.await_args.args[0]
    assert "Dushanba" in status_text
    assert "Chorshanba" in status_text
    assert "Juma" in status_text
    assert "12:00" in status_text
    assert "Reading: 36-37-38-39 betlar" in status_text
    assert "(kiritilmagan)" in status_text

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
