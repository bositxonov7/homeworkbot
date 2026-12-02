from __future__ import annotations

import datetime
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Python datetime.weekday(): Monday=0, Wednesday=2, Friday=4
PYTHON_WEEKDAY_TO_NAME: dict[int, str] = {
    0: "monday",
    1: "tuesday",
    2: "wednesday",
    3: "thursday",
    4: "friday",
    5: "saturday",
    6: "sunday",
}

WEEKDAY_LABELS_UZ: dict[int, str] = {
    0: "Dushanba",
    1: "Seshanba",
    2: "Chorshanba",
    3: "Payshanba",
    4: "Juma",
    5: "Shanba",
    6: "Yakshanba",
}


@dataclass(frozen=True)
class ScheduleConfig:
    """Automatic lesson progression configuration."""

    start_date: datetime.date
    weekdays: tuple[int, ...]
    vocab_start: int
    vocab_step: int
    reading_start: int
    reading_step: int
    grammar: str
    title: str


@dataclass(frozen=True)
class ScheduledLesson:
    """Computed or overridden homework for a specific calendar date."""

    target_date: datetime.date
    weekday_idx: int
    weekday_name: str
    weekday_uz: str
    lesson_number: int
    content: str
    is_override: bool = False


def load_schedule_and_overrides(
    json_path: Path,
) -> tuple[ScheduleConfig, dict[str, Any]]:
    """Read schedule configuration and date overrides from homeworks.json."""
    if not json_path.exists():
        raise FileNotFoundError(f"Jadval fayli topilmadi: {json_path}")

    raw = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "schedule" not in raw:
        raise ValueError("homeworks.json ichida 'schedule' bo'limi bo'lishi kerak.")

    sched = raw["schedule"]
    start_date = datetime.date.fromisoformat(str(sched["start_date"]))
    weekdays = tuple(int(d) for d in sched.get("weekdays", [0, 2, 4]))
    config = ScheduleConfig(
        start_date=start_date,
        weekdays=weekdays,
        vocab_start=int(sched.get("vocab_start", 19)),
        vocab_step=int(sched.get("vocab_step", 2)),
        reading_start=int(sched.get("reading_start", 36)),
        reading_step=int(sched.get("reading_step", 4)),
        grammar=str(sched.get("grammar", "revision")).strip() or "revision",
        title=str(sched.get("title", "Homework")).strip() or "Homework",
    )
    overrides = raw.get("overrides") or {}
    if not isinstance(overrides, dict):
        overrides = {}
    return config, overrides


def _format_override_entry(entry: Any, title: str) -> str:
    if isinstance(entry, str):
        text = entry.strip()
        if not text:
            return ""
        return text if text.lower().startswith(title.lower()) else f"{title}\n\n{text}"

    if isinstance(entry, dict):
        entry_title = str(entry.get("title") or title).strip() or title
        items = entry.get("items")
        if isinstance(items, list):
            clean = [str(x).strip() for x in items if str(x).strip()]
            if clean:
                bullets = "\n".join(f"• {item}" for item in clean)
                return f"{entry_title}\n\n{bullets}"
        text = str(entry.get("text") or "").strip()
        if text:
            return text if text.lower().startswith(entry_title.lower()) else f"{entry_title}\n\n{text}"
    return ""


def count_lesson_index(config: ScheduleConfig, target_date: datetime.date) -> int | None:
    """Return 0-based lesson index for target_date, or None if not a lesson day."""
    if target_date < config.start_date or target_date.weekday() not in config.weekdays:
        return None

    # Count weekdays matching config.weekdays in [start_date, target_date]
    total_days = (target_date - config.start_date).days
    full_weeks, extra_days = divmod(total_days + 1, 7)
    count = full_weeks * len(config.weekdays)

    start_wd = config.start_date.weekday()
    for offset in range(extra_days):
        if (start_wd + offset) % 7 in config.weekdays:
            count += 1

    return count - 1


def build_lesson_text(config: ScheduleConfig, lesson_index: int) -> str:
    """Format the automatic homework message for a 0-based lesson index."""
    vocab_from = config.vocab_start + lesson_index * config.vocab_step
    vocab_to = vocab_from + config.vocab_step - 1
    reading_from = config.reading_start + lesson_index * config.reading_step
    reading_pages = "-".join(
        str(p) for p in range(reading_from, reading_from + config.reading_step)
    )

    return (
        f"{config.title}\n\n"
        f"• Vocabulary: {vocab_from}-{vocab_to} unitlar\n"
        f"• Reading: {reading_pages} betlar\n"
        f"• Grammar: {config.grammar}"
    )


def get_lesson_for_date(
    json_path: Path, target_date: datetime.date
) -> ScheduledLesson | None:
    """Return the lesson for target_date if it is a scheduled day or overridden."""
    config, overrides = load_schedule_and_overrides(json_path)
    date_key = target_date.isoformat()
    wd = target_date.weekday()
    wd_name = PYTHON_WEEKDAY_TO_NAME[wd]
    wd_uz = WEEKDAY_LABELS_UZ[wd]

    if date_key in overrides:
        override_text = _format_override_entry(overrides[date_key], config.title)
        if override_text:
            idx = count_lesson_index(config, target_date)
            return ScheduledLesson(
                target_date=target_date,
                weekday_idx=wd,
                weekday_name=wd_name,
                weekday_uz=wd_uz,
                lesson_number=(idx + 1) if idx is not None else 0,
                content=override_text,
                is_override=True,
            )

    idx = count_lesson_index(config, target_date)
    if idx is None:
        return None

    return ScheduledLesson(
        target_date=target_date,
        weekday_idx=wd,
        weekday_name=wd_name,
        weekday_uz=wd_uz,
        lesson_number=idx + 1,
        content=build_lesson_text(config, idx),
        is_override=False,
    )


def get_relevant_lesson(json_path: Path, now_date: datetime.date) -> ScheduledLesson:
    """Return today's lesson if today is a lesson day, otherwise the next upcoming lesson."""
    config, _ = load_schedule_and_overrides(json_path)
    cursor = max(now_date, config.start_date)

    for offset in range(14):
        candidate = cursor + datetime.timedelta(days=offset)
        lesson = get_lesson_for_date(json_path, candidate)
        if lesson is not None:
            return lesson

    raise RuntimeError("Jadvalda yaqin 14 kun ichida dars kuni topilmadi.")


def get_upcoming_lessons(
    json_path: Path, from_date: datetime.date, count: int = 6
) -> list[ScheduledLesson]:
    """Return the next `count` scheduled lessons starting at max(from_date, start_date)."""
    config, _ = load_schedule_and_overrides(json_path)
    cursor = max(from_date, config.start_date)
    lessons: list[ScheduledLesson] = []

    offset = 0
    while len(lessons) < count and offset < 60:
        candidate = cursor + datetime.timedelta(days=offset)
        lesson = get_lesson_for_date(json_path, candidate)
        if lesson is not None:
            lessons.append(lesson)
        offset += 1

    return lessons


def strip_homework_header(content: str) -> str:
    """Remove leading 'Homework' header line for compact multi-day listings."""
    lines = content.strip().splitlines()
    if lines and lines[0].strip().lower() == "homework":
        return "\n".join(lines[1:]).strip()
    return content.strip()
