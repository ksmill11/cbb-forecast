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
from pipeline.models import cover
from pipeline.models.game import GROUPS, GameModel, forecast
from pipeline.sources.overrides import load_overrides

LOG = config.ROOT / "predictions"
DISAGREES = 2.0  # points between our margin and the line before a game is flagged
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
    grouped = pd.DataFrame({g: parts[[c for c in GROUPS[g] if c in parts]].sum(axis=1)
                            for g in model.groups})
    return [[{"group": g, "points": round(float(v), 2)}
             for g, v in row.sort_values(key=abs, ascending=False).items()]
            for _, row in grouped.iterrows()]


def current_lines(lines: pd.DataFrame | None) -> pd.DataFrame:
    """The middle spreads across sportsbooks, as home-side margins, for each game.

    With an even number of books there are two middle spreads, `low` and `high`. We never average
    them, because nobody could bet the result (+2.75, for example).
    Read only after the forecast is finished. Lines are never an input to it.
    """
    if lines is None or lines.empty:
        return pd.DataFrame(columns=["low", "high", "total", "open_margin", "books", "seen_at"])
    known = lines.dropna(subset=["spread"]).groupby("game_id")
    columns = ["spread", "total", "spread_open"]
    numbers = known[columns].quantile(0.5, interpolation="lower").astype("float64")
    upper = known["spread"].quantile(0.5, interpolation="higher").astype("float64")
    return pd.DataFrame({"low": -upper, "high": -numbers["spread"], "total": numbers["total"],
                         "open_margin": -numbers["spread_open"], "books": known.size(),
                         "seen_at": known["seen_at"].min()})


def middle_line(margin: float, low: float, high: float) -> float:
    """The middle spread closer to our forecast, so that a gap is never overstated."""
    return low if abs(margin - low) <= abs(margin - high) else high


def compare_with_line(margin: float, total: float, line: pd.Series | None) -> dict:
    """How far the published forecast is from the line, and whether that gap is 2+ points."""
    if line is None:
        return {"line": None, "margin_gap": None, "disagrees": None}
    line_margin = middle_line(margin, line["low"], line["high"])
    gap = round(float(margin - line_margin), 1)  # positive: we rate the home team higher

    def number(value: float) -> float | None:
        return None if pd.isna(value) else round(float(value), 2)

    return {"line": {"margin": number(line_margin), "total": number(line["total"]),
                     "open_margin": number(line["open_margin"]), "books": int(line["books"]),
                     "seen_at": line["seen_at"]},
            "margin_gap": gap, "disagrees": bool(abs(gap) >= DISAGREES)}


def upcoming(tables: dict[str, pd.DataFrame], now: datetime, days: int = 2,
             listed: pd.DataFrame | None = None) -> pd.DataFrame:
    """Features for games that have not started, today and tomorrow.

    `listed` holds players known to be in or out. Without it, only manual/overrides.csv is used.
    """
    today = pd.Timestamp(now).tz_convert(config.EASTERN).tz_localize(None).normalize()
    dates = [today + pd.Timedelta(days=d) for d in range(days)]
    games = tables["games"]
    seasons = sorted(games["season"].unique())
    f, ratings = build_features(tables, seasons, dates)
    if ratings is not None and len(ratings):  # for the website's ratings page
        config.STATE.mkdir(parents=True, exist_ok=True)
        ratings[ratings["as_of"] <= today].to_parquet(
            config.STATE / "ratings_latest.parquet", index=False)
    f = f.merge(games[["game_id", "tip_known", "home_name", "away_name"]], on="game_id")
    f = apply_overrides(f, tables["player_games"],
                        load_overrides() if listed is None else listed)
    return f[predictable(f, now)].reset_index(drop=True)


def predict(tables: dict[str, pd.DataFrame], model: GameModel, now: datetime | None = None,
            f: pd.DataFrame | None = None) -> list[dict]:
    now = now or datetime.now(UTC)
    f = upcoming(tables, now) if f is None else f
    games = tables["games"]
    today = pd.Timestamp(now).tz_convert(config.EASTERN).tz_localize(None).normalize()
    if f.empty:
        return []
    model.check_inputs(f)  # never quietly publish a forecast made without part of its inputs
    finals = games[(games["status"] == "final") & (games["date"] < today)]
    waiting = games[(games["status"].isin(["scheduled", "in_progress"]))
                    & (games["date"] < today) & (games["date"] >= today - pd.Timedelta(days=3))]
    out = forecast(model, f)
    why = reasons(model, f)
    lines = current_lines(tables.get("lines"))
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
        **compare_with_line(round(p.margin, 1), p.total,
                            lines.loc[g.game_id] if g.game_id in lines.index else None),
        # Kept so we can later check that past ratings were never rewritten.
        "inputs": {"base_margin": round(g.base_margin, 3),
                   "torvik_margin": None if pd.isna(g.torvik_margin)
                   else round(g.torvik_margin, 3)},
        "results_through": f"{finals['date'].max():%Y-%m-%d}",
        "results_missing": len(waiting),
    } for i, (g, p) in enumerate(zip(f.itertuples(), out.itertuples(), strict=True))]


def suggest(rows: list[dict], log: pd.DataFrame, slope: float) -> list[dict]:
    """Suggest a side wherever its estimated chance to cover is better than break-even.

    A suggestion is made once, at the line of that moment, and later runs never replace it.
    Otherwise suggestions that aged badly could quietly drop out of the record.
    """
    earlier = first_suggestions(log)
    taken = set(earlier["game_id"]) if len(earlier) else set()
    for row in rows:
        row["suggestion"], row["cover_chance"] = None, None
        if not row["margin_gap"] or cover.looks_backwards(row["margin"], row["line"]["margin"]):
            continue
        likely = cover.chance(row["margin_gap"], row["sd_margin"], slope)
        row["cover_chance"] = round(likely, 4)
        if likely <= cover.BREAK_EVEN or row["game_id"] in taken:
            continue
        home, line = row["margin_gap"] > 0, row["line"]["margin"]
        row["suggestion"] = {"side": row["home"] if home else row["away"], "home_side": home,
                             "spread": -line if home else line, "gap": abs(row["margin_gap"]),
                             "chance": round(likely, 4)}
    return rows


def still_suggested(suggestion: dict | None, chance: float | None, gap: float | None) -> bool:
    """Whether the newest prediction still backs a side that was suggested earlier.

    The first suggestion always stays in the record. This only decides whether to keep showing it.
    """
    return bool(suggestion and chance and gap and chance > cover.BREAK_EVEN
                and (gap > 0) == suggestion["home_side"])


def first_suggestions(log: pd.DataFrame) -> pd.DataFrame:
    if log.empty or "suggestion" not in log:
        return pd.DataFrame()
    made = log[log["suggestion"].map(lambda s: isinstance(s, dict))]
    return made.sort_values("logged_at").drop_duplicates("game_id")


def write_log(rows: list[dict], folder: Path | None = None) -> Path | None:
    if not rows:
        return None
    logged = datetime.fromisoformat(rows[0]["logged_at"])
    season = config.current_season(logged.astimezone(config.EASTERN))
    path = (folder or LOG) / str(season) / f"{logged:%Y%m%dT%H%M%SZ}.jsonl"
    text = "".join(json.dumps(row) + "\n" for row in rows)  # fail before creating the file
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as handle:  # "x" refuses to overwrite an existing file
        handle.write(text)
    return path


def read_log(folder: Path | None = None) -> pd.DataFrame:
    """Official predictions: for each game, the last one logged before tip-off."""
    rows = [json.loads(line) for path in sorted((folder or LOG).glob("2*/*.jsonl"))
            for line in path.read_text().splitlines()]
    if not rows:
        return pd.DataFrame()
    log = pd.DataFrame(rows)
    log["logged_at"] = pd.to_datetime(log["logged_at"], utc=True)
    log["tip_utc"] = pd.to_datetime(log["tip_utc"], utc=True)
    return log


def newest(log: pd.DataFrame) -> pd.DataFrame:
    """The last prediction for each game, preferring ones made with every input.

    Each logged row records its own inputs, so this never depends on how a game ended.
    """
    whole = log["inputs"].map(
        lambda x: not isinstance(x, dict) or None not in x.values()) if "inputs" in log else True
    return log.assign(whole=whole).sort_values(["whole", "logged_at"]).drop_duplicates(
        "game_id", keep="last").drop(columns="whole")


def official(log: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """The newest prediction made before the real tip time. Any made later is dropped."""
    actual = games[["game_id", "tip_utc", "date"]].rename(
        columns={"tip_utc": "real_tip", "date": "real_date"})
    d = log.merge(actual, on="game_id")
    early = d["logged_at"] < d["real_tip"]
    return newest(d[early])
