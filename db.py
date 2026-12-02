from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"

VALID_WEEKDAYS: tuple[str, ...] = ("monday", "wednesday", "friday")

# Python datetime.weekday(): Monday=0, Wednesday=2, Friday=4
PYTHON_WEEKDAY_TO_NAME: dict[int, str] = {
    0: "monday",
    2: "wednesday",
    4: "friday",
}

WEEKDAY_LABELS_UZ: dict[str, str] = {
    "monday": "Dushanba",
    "wednesday": "Chorshanba",
    "friday": "Juma",
}


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    """Create SQLite tables if they do not exist."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS recipients (
                chat_id INTEGER PRIMARY KEY,
                chat_type TEXT NOT NULL,
                title TEXT,
                username TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS homeworks (
                weekday TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS send_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sent_date TEXT NOT NULL,
                weekday TEXT NOT NULL,
                chat_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                error TEXT,
                sent_at TEXT NOT NULL,
                UNIQUE(sent_date, weekday, chat_id)
            );
            """
        )


def format_homework_entry(entry: Any) -> str:
    """Format a JSON or string homework entry into a plain-text message."""
    if entry is None:
        return ""

    if isinstance(entry, str):
        text = entry.strip()
        if not text:
            return ""
        if text.lower().startswith("homework"):
            return text
        return f"Homework\n\n{text}"

    if isinstance(entry, dict):
        title = str(entry.get("title") or "Homework").strip() or "Homework"
        raw_text = str(entry.get("text") or "").strip()
        raw_items = entry.get("items")

        if isinstance(raw_items, list):
            items = [str(item).strip() for item in raw_items if str(item).strip()]
            if items:
                bullets = "\n".join(f"• {item}" for item in items)
                return f"{title}\n\n{bullets}"

        if raw_text:
            if raw_text.lower().startswith(title.lower()):
                return raw_text
            return f"{title}\n\n{raw_text}"

        return ""

    raise ValueError(f"Noto'g'ri uyga vazifa formati: {type(entry).__name__}")


def upsert_recipient(
    db_path: Path,
    chat_id: int,
    chat_type: str,
    title: str | None = None,
    username: str | None = None,
    is_active: bool = True,
) -> None:
    """Insert or update a recipient (group or private user)."""
    now_iso = _utc_now_iso()
    active_val = 1 if is_active else 0
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO recipients (chat_id, chat_type, title, username, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                chat_type = excluded.chat_type,
                title = COALESCE(excluded.title, recipients.title),
                username = COALESCE(excluded.username, recipients.username),
                is_active = excluded.is_active,
                updated_at = excluded.updated_at
            """,
            (chat_id, chat_type, title, username, active_val, now_iso, now_iso),
        )


def deactivate_recipient(db_path: Path, chat_id: int) -> None:
    """Mark a recipient inactive (e.g., stopped bot or removed from group)."""
    now_iso = _utc_now_iso()
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE recipients SET is_active = 0, updated_at = ? WHERE chat_id = ?",
            (now_iso, chat_id),
        )


def get_active_recipients(db_path: Path) -> list[dict[str, Any]]:
    """Return all active recipients ordered by creation time."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT chat_id, chat_type, title, username
            FROM recipients
            WHERE is_active = 1
            ORDER BY created_at ASC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_all_recipients(db_path: Path) -> list[dict[str, Any]]:
    """Return all recipients (active and inactive) for inspection."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT chat_id, chat_type, title, username, is_active, created_at, updated_at
            FROM recipients
            ORDER BY is_active DESC, created_at ASC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def sync_homeworks_from_json(db_path: Path, json_path: Path) -> dict[str, str]:
    """Sync homeworks from JSON file into SQLite, returning active weekday contents."""
    if not json_path.exists():
        return get_all_homeworks(db_path)

    raw_data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        raise ValueError("homeworks.json ildizi JSON obyekt bo'lishi kerak.")

    now_iso = _utc_now_iso()
    synced: dict[str, str] = {}

    with _connect(db_path) as conn:
        for weekday in VALID_WEEKDAYS:
            formatted = format_homework_entry(raw_data.get(weekday))
            if formatted:
                conn.execute(
                    """
                    INSERT INTO homeworks (weekday, content, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(weekday) DO UPDATE SET
                        content = excluded.content,
                        updated_at = excluded.updated_at
                    """,
                    (weekday, formatted, now_iso),
                )
                synced[weekday] = formatted
            else:
                conn.execute("DELETE FROM homeworks WHERE weekday = ?", (weekday,))

    return synced


def set_homework(
    db_path: Path,
    weekday: str,
    items: list[str] | None = None,
    text: str | None = None,
    json_path: Path | None = None,
) -> str:
    """Set or update a weekday homework in SQLite and optionally homeworks.json."""
    normalized = weekday.strip().lower()
    if normalized not in VALID_WEEKDAYS:
        raise ValueError(f"Kun faqat quyidagilardan biri bo'lishi kerak: {', '.join(VALID_WEEKDAYS)}")

    entry: dict[str, Any] = {"title": "Homework"}
    if items is not None:
        entry["items"] = [item.strip() for item in items if item.strip()]
    elif text is not None:
        entry["text"] = text.strip()
    else:
        entry["items"] = []

    formatted = format_homework_entry(entry)
    now_iso = _utc_now_iso()

    with _connect(db_path) as conn:
        if formatted:
            conn.execute(
                """
                INSERT INTO homeworks (weekday, content, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(weekday) DO UPDATE SET
                    content = excluded.content,
                    updated_at = excluded.updated_at
                """,
                (normalized, formatted, now_iso),
            )
        else:
            conn.execute("DELETE FROM homeworks WHERE weekday = ?", (normalized,))

    if json_path is not None:
        data: dict[str, Any] = {}
        if json_path.exists():
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        for day in VALID_WEEKDAYS:
            data.setdefault(day, {"title": "Homework", "items": []})
        data[normalized] = entry
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return formatted


def get_homework(db_path: Path, weekday: str) -> str | None:
    """Fetch homework content for a given weekday ('monday', 'wednesday', 'friday')."""
    normalized = weekday.strip().lower()
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT content FROM homeworks WHERE weekday = ?",
            (normalized,),
        ).fetchone()
    return str(row["content"]) if row else None


def get_all_homeworks(db_path: Path) -> dict[str, str]:
    """Return all configured homeworks keyed by weekday."""
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT weekday, content FROM homeworks").fetchall()
    return {str(row["weekday"]): str(row["content"]) for row in rows}


def get_relevant_homework(db_path: Path, now: datetime) -> tuple[str, str] | None:
    """Return today's homework if available, otherwise the nearest upcoming/configured one."""
    all_hw = get_all_homeworks(db_path)
    if not all_hw:
        return None

    today_name = PYTHON_WEEKDAY_TO_NAME.get(now.weekday())
    if today_name and today_name in all_hw:
        return today_name, all_hw[today_name]

    # Look ahead through the 7-day cycle for the next scheduled day with homework
    for offset in range(1, 8):
        candidate_idx = (now.weekday() + offset) % 7
        candidate_name = PYTHON_WEEKDAY_TO_NAME.get(candidate_idx)
        if candidate_name and candidate_name in all_hw:
            return candidate_name, all_hw[candidate_name]

    return None


def was_sent_for_date(db_path: Path, sent_date: str, weekday: str, chat_id: int) -> bool:
    """Check if homework was already successfully delivered to chat_id on sent_date."""
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT 1 FROM send_logs
            WHERE sent_date = ? AND weekday = ? AND chat_id = ? AND status = 'sent'
            """,
            (sent_date, weekday, chat_id),
        ).fetchone()
    return row is not None


def log_send(
    db_path: Path,
    sent_date: str,
    weekday: str,
    chat_id: int,
    status: str,
    error: str | None = None,
) -> None:
    """Record or update delivery status for a chat on a given date."""
    now_iso = _utc_now_iso()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO send_logs (sent_date, weekday, chat_id, status, error, sent_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(sent_date, weekday, chat_id) DO UPDATE SET
                status = excluded.status,
                error = excluded.error,
                sent_at = excluded.sent_at
            """,
            (sent_date, weekday, chat_id, status, error, now_iso),
        )


def get_send_logs(db_path: Path, limit: int = 50) -> list[dict[str, Any]]:
    """Fetch recent delivery logs."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT sent_date, weekday, chat_id, status, error, sent_at
            FROM send_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
