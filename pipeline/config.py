"""Paths, seasons and limits. A season is named by the year it ends in: 2027 is 2026-27."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA = Path(os.environ.get("CBB_DATA_DIR") or ROOT / "data")
RAW = DATA / "raw"
TABLES = DATA / "tables"
FEATURES = DATA / "features"
STATE = DATA / "state"
MANUAL = ROOT / "manual"
REFERENCE = ROOT / "reference"

EASTERN = ZoneInfo("America/New_York")
USER_AGENT = "cbb-forecast/0.1"

FIRST_SEASON = 2015
# Our own ceiling on CollegeBasketballData calls. The free tier allows 1,000 a month.
CBBD_MONTHLY_CAP = 800


def current_season(now: datetime | None = None) -> int:
    """Seasons run November to April; from May on we look ahead to the next one."""
    now = now or datetime.now(EASTERN)
    return now.year + 1 if now.month >= 5 else now.year


def all_seasons() -> list[int]:
    return list(range(FIRST_SEASON, current_season() + 1))
