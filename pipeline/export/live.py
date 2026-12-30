"""Log live predictions before tip-off.

Each run writes one new file, predictions/<season>/<run time>.jsonl. Files are never edited or
deleted. A game may be predicted by several runs; the last one before tip-off is the official one.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from pipeline import config
from pipeline.features.build import build_features
from pipeline.features.context import apply_overrides
from pipeline.models.game import GameModel, forecast
from pipeline.sources.overrides import load_overrides

LOG = config.ROOT / "predictions"
SAFETY = timedelta(minutes=5)  # do not log a game that is about to start


def predictable(f: pd.DataFrame, now: datetime) -> pd.Series:
    """Only games that certainly have not started.

    If the tip time is not announced we only accept the game before its date begins.
    """
    latest = pd.Timestamp(now) + SAFETY
    tomorrow = pd.Timestamp(now).tz_convert(config.EASTERN).tz_localize(None).normalize()
    return ((f["status"] == "scheduled")
            & ((f["tip_known"] & (f["tip_utc"] > latest))
               | (~f["tip_known"] & (f["date"] > tomorrow))))


def reasons(model: GameModel, f: pd.DataFrame) -> list[list[dict]]:
    """Points each group of features adds to the home side's margin."""
    parts = model.linear["margin"].contributions(f)
    from pipeline.models.game import GROUPS

    grouped = pd.DataFrame({g: parts[[c for c in GROUPS[g] if c in parts]].sum(axis=1)
                            for g in model.groups})
    return [[{"group": g, "points": round(float(v), 2)}
             for g, v in row.sort_values(key=abs, ascending=False).items()]
            for _, row in grouped.iterrows()]


def predict(tables: dict[str, pd.DataFrame], model: GameModel, now: datetime | None = None,
            days: int = 2) -> list[dict]:
    now = now or datetime.now(UTC)
    today = pd.Timestamp(now).tz_convert(config.EASTERN).tz_localize(None).normalize()
    dates = [today + pd.Timedelta(days=d) for d in range(days)]
    games = tables["games"]
    seasons = sorted(games["season"].unique())
    f, ratings = build_features(tables, seasons, dates)
    f = f.merge(games[["game_id", "tip_known", "home_name", "away_name"]], on="game_id")
    f = apply_overrides(f, tables["player_games"], load_overrides())
    f = f[predictable(f, now)].reset_index(drop=True)
    if f.empty:
        return []
    finals = games[(games["status"] == "final") & (games["date"] < today)]
    waiting = games[(games["status"].isin(["scheduled", "in_progress"]))
                    & (games["date"] < today) & (games["date"] >= today - pd.Timedelta(days=3))]
    out = forecast(model, f)
    why = reasons(model, f)
    return [{
        "game_id": int(g.game_id), "logged_at": now.isoformat(timespec="seconds"),
        "model": model.version, "tip_utc": g.tip_utc.isoformat() if g.tip_known else None,
        "date": f"{g.date:%Y-%m-%d}", "home_id": int(g.home_id), "away_id": int(g.away_id),
        "home": g.home_name, "away": g.away_name, "neutral": bool(g.neutral),
        "home_score": round(p.home_score, 1), "away_score": round(p.away_score, 1),
        "margin": round(p.margin, 1), "total": round(p.total, 1),
        "home_win": round(p.home_win, 4),
        "margin_range": [p.margin_low, p.margin_high], "total_range": [p.total_low, p.total_high],
        "sd_margin": round(p.sd_margin, 2), "sd_total": round(p.sd_total, 2),
        "reasons": why[i],
        # Kept so we can later check that past ratings were never rewritten.
        "inputs": {"base_margin": round(g.base_margin, 3),
                   "torvik_margin": None if pd.isna(g.torvik_margin)
                   else round(g.torvik_margin, 3)},
        "results_through": f"{finals['date'].max():%Y-%m-%d}",
        "results_missing": len(waiting),
    } for i, (g, p) in enumerate(zip(f.itertuples(), out.itertuples(), strict=True))]


def write_log(rows: list[dict], folder: Path | None = None) -> Path | None:
    if not rows:
        return None
    logged = datetime.fromisoformat(rows[0]["logged_at"])
    season = config.current_season(logged.astimezone(config.EASTERN))
    path = (folder or LOG) / str(season) / f"{logged:%Y%m%dT%H%M%SZ}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as handle:  # "x" refuses to overwrite an existing file
        handle.writelines(json.dumps(row) + "\n" for row in rows)
    return path


def read_log(folder: Path | None = None) -> pd.DataFrame:
    """Official predictions: for each game, the last one logged before tip-off."""
    rows = [json.loads(line) for path in sorted((folder or LOG).glob("*/*.jsonl"))
            for line in path.read_text().splitlines()]
    if not rows:
        return pd.DataFrame()
    log = pd.DataFrame(rows)
    log["logged_at"] = pd.to_datetime(log["logged_at"], utc=True)
    log["tip_utc"] = pd.to_datetime(log["tip_utc"], utc=True)
    return log


def official(log: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Keep the last prediction before the real tip time, dropping any made too late."""
    actual = games[["game_id", "tip_utc", "date"]].rename(
        columns={"tip_utc": "real_tip", "date": "real_date"})
    d = log.merge(actual, on="game_id")
    early = d["logged_at"] < d["real_tip"]
    return d[early].sort_values("logged_at").drop_duplicates("game_id", keep="last")
