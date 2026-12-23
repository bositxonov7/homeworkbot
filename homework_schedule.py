from datetime import date, timedelta

SCHEDULE_DAYS = {0, 2, 4}  # Mon, Wed, Fri
ANCHOR_DATE = date(2026, 12, 23)
ANCHOR_UNIT_START = 33
ANCHOR_PAGE_START = 64
STEP_UNITS = 2
STEP_PAGES = 4


def count_sessions(start: date, end: date) -> int:
    if start == end:
        return 0
    step = 1 if end > start else -1
    cur = start
    count = 0
    while cur != end:
        cur += timedelta(days=step)
        if cur.weekday() in SCHEDULE_DAYS:
            count += step
    return count


def get_homework(target_date: date | None = None) -> dict:
    d = target_date or date.today()
    sessions = count_sessions(ANCHOR_DATE, d)
    unit_start = ANCHOR_UNIT_START + sessions * STEP_UNITS
    page_start = ANCHOR_PAGE_START + sessions * STEP_PAGES
    return {
        "date": d.isoformat(),
        "units": f"{unit_start}-{unit_start + 1}",
        "pages": f"{page_start}-{page_start + STEP_PAGES - 1}",
        "unit_start": unit_start,
        "unit_end": unit_start + 1,
        "page_start": page_start,
        "page_end": page_start + STEP_PAGES - 1,
    }
