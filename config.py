from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    """Application configuration loaded from environment variables."""

    bot_token: str
    timezone_name: str
    timezone: ZoneInfo
    send_hour: int
    send_minute: int
    db_path: Path
    homeworks_file: Path


def _resolve_path(raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else BASE_DIR / path


def load_settings(env_path: Path | None = None, require_token: bool = True) -> Settings:
    """Load settings from .env and process environment."""
    target_env = env_path or (BASE_DIR / ".env")
    if target_env.exists():
        load_dotenv(target_env, override=False)

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if require_token and not bot_token:
        raise ValueError("BOT_TOKEN muhit o'zgaruvchisi topilmadi (.env faylini tekshiring).")

    timezone_name = os.getenv("TIMEZONE", "Asia/Tashkent").strip() or "Asia/Tashkent"
    timezone = ZoneInfo(timezone_name)

    send_hour = int(os.getenv("SEND_HOUR", "12"))
    send_minute = int(os.getenv("SEND_MINUTE", "0"))
    if not (0 <= send_hour <= 23 and 0 <= send_minute <= 59):
        raise ValueError("SEND_HOUR (0-23) va SEND_MINUTE (0-59) noto'g'ri.")

    db_path = _resolve_path(os.getenv("DB_PATH", "homework_bot.db"))
    homeworks_file = _resolve_path(os.getenv("HOMEWORKS_FILE", "homeworks.json"))

    return Settings(
        bot_token=bot_token,
        timezone_name=timezone_name,
        timezone=timezone,
        send_hour=send_hour,
        send_minute=send_minute,
        db_path=db_path,
        homeworks_file=homeworks_file,
    )
