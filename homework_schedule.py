from __future__ import annotations

from dataclasses import dataclass
import datetime
import json
from pathlib import Path
from typing import Any

SCHEDULE_DAYS = {0, 2, 4}  # Mon, Wed, Fri
WEEKDAY_UZ = {
    0: "Dushanba",
    1: "Seshanba",
    2: "Chorshanba",
    3: "Payshanba",
    4: "Juma",
    5: "Shanba",
    6: "Yakshanba",
}


@dataclass
class ScheduleConfig:
    anchor_date: datetime.date = datetime.date(2026, 12, 23)
    vocab_start: int = 33
    reading_start: int = 64
    vocab_step: int = 2
    reading_step: int = 4
    grammar: str = "Vocabulary"


@dataclass
class Lesson:
    target_date: datetime.date
    weekday_uz: str
    content: str


def load_schedule_and_overrides(homeworks_file: str | Path) -> tuple[ScheduleConfig, dict[str, Any]]:
    path = Path(homeworks_file)
    config = ScheduleConfig()
    overrides: dict[str, Any] = {}

    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            overrides = data.get("overrides", {}) if isinstance(data.get("overrides"), dict) else {}
            anchor_raw = data.get("anchor_date") or data.get("start_date")
            if anchor_raw:
                config.anchor_date = datetime.date.fromisoformat(str(anchor_raw))
            config.vocab_start = int(data.get("unit_start", data.get("vocab_start", config.vocab_start)))
            config.reading_start = int(data.get("page_start", data.get("reading_start", config.reading_start)))
            config.vocab_step = int(data.get("step_units", data.get("vocab_step", config.vocab_step)))
            config.reading_step = int(data.get("step_pages", data.get("reading_step", config.reading_step)))
            config.grammar = str(data.get("book", data.get("grammar", config.grammar)))

    return config, overrides


def count_sessions(start: datetime.date, end: datetime.date) -> int:
    if start == end:
        return 0
    if end > start:
        cur = start
        count = 0
        while cur < end:
            cur += datetime.timedelta(days=1)
            if cur.weekday() in SCHEDULE_DAYS:
                count += 1
        return count

    cur = end
    count = 0
    while cur < start:
        if cur.weekday() in SCHEDULE_DAYS:
            count += 1
        cur += datetime.timedelta(days=1)
    return -count


def get_homework(target_date: datetime.date | None = None, homeworks_file: str | Path | None = None) -> dict[str, Any]:
    config, overrides = load_schedule_and_overrides(homeworks_file or "homeworks.json")
    d = target_date or datetime.date.today()

    override_key = d.isoformat()
    if override_key in overrides and isinstance(overrides[override_key], dict):
        ov = overrides[override_key]
        unit_start = int(ov["unit_start"])
        page_start = int(ov["page_start"])
    else:
        sessions = count_sessions(config.anchor_date, d)
        unit_start = config.vocab_start + sessions * config.vocab_step
        page_start = config.reading_start + sessions * config.reading_step

    unit_end = unit_start + config.vocab_step - 1
    page_end = page_start + config.reading_step - 1

    return {
        "date": d.isoformat(),
        "units": f"{unit_start}-{unit_end}",
        "pages": f"{page_start}-{page_end}",
        "unit_start": unit_start,
        "unit_end": unit_end,
        "page_start": page_start,
        "page_end": page_end,
        "grammar": config.grammar,
    }


def _next_or_same_schedule_day(d: datetime.date) -> datetime.date:
    cur = d
    while cur.weekday() not in SCHEDULE_DAYS:
        cur += datetime.timedelta(days=1)
    return cur


def _format_lesson(d: datetime.date, info: dict[str, Any]) -> Lesson:
    weekday = WEEKDAY_UZ[d.weekday()]
    content = (
        f"📚 Uyga vazifa ({weekday}, {d.strftime('%d.%m.%Y')})\n"
        f"• {info['grammar']}: Unit {info['units']}\n"
        f"• Betlar: {info['pages']}"
    )
    return Lesson(target_date=d, weekday_uz=weekday, content=content)


def get_relevant_lesson(homeworks_file: str | Path, today: datetime.date) -> Lesson:
    target = _next_or_same_schedule_day(today)
    return _format_lesson(target, get_homework(target, homeworks_file))


def get_upcoming_lessons(homeworks_file: str | Path, today: datetime.date, count: int = 6) -> list[Lesson]:
    lessons: list[Lesson] = []
    cur = _next_or_same_schedule_day(today)
    for _ in range(count):
        lessons.append(_format_lesson(cur, get_homework(cur, homeworks_file)))
        cur += datetime.timedelta(days=1)
        cur = _next_or_same_schedule_day(cur)
    return lessons


def strip_homework_header(content: str) -> str:
    lines = content.splitlines()
    if len(lines) > 1 and lines[0].startswith("📚"):
        return "\n".join(lines[1:]).strip()
    return content.strip()
