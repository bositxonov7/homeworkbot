from datetime import date

START_DATE = date(2026, 12, 23)
BASE_UNITS = (33, 34)
BASE_PAGES = (64, 67)
STEP_UNITS = 2
STEP_PAGES = 4


def get_homework_for_date(target_date: date) -> dict:
    # Jadval Mon/Wed/Fri qadamlarini target_date ga moslab hisoblang
    units_start, units_end = BASE_UNITS
    pages_start, pages_end = BASE_PAGES
    return {
        "date": target_date.isoformat(),
        "units": f"{units_start}-{units_end}",
        "pages": f"{pages_start}-{pages_end}",
    }
