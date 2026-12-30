"""Manual player availability from manual/overrides.csv, which you edit by hand."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from pipeline import config

COLUMNS = ["game_date", "team", "player", "status", "note", "entered_at"]
STATUSES = {"out", "doubtful", "questionable", "available"}


def load_overrides(path: Path | None = None) -> pd.DataFrame:
    path = path or config.MANUAL / "overrides.csv"
    frame = pd.read_csv(path, dtype=str)
    if list(frame.columns) != COLUMNS:
        raise ValueError(f"{path.name}: columns must be {', '.join(COLUMNS)}")
    frame["status"] = frame["status"].str.strip().str.lower()
    bad = sorted(set(frame["status"].dropna()) - STATUSES)
    if bad or frame[["game_date", "team", "player", "status"]].isna().any().any():
        raise ValueError(f"{path.name}: missing value or unknown status {bad}")
    frame["game_date"] = pd.to_datetime(frame["game_date"], format="%Y-%m-%d")
    return frame
