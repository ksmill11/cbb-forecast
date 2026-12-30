"""Backtest of the player stat lines: docs/players.md, and docs/player-test.json (run once)."""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime

import pandas as pd

from pipeline import config
from pipeline.evaluate.backtest import TEST, VALIDATE
from pipeline.features.players import build_player_rows
from pipeline.models.players import SHOWN, PlayerModel, add_context
from pipeline.quality import _markdown

FIRST = 2016
YEARS = 4  # seasons of training data; the way minutes are shared out changes slowly
FOLDER = config.ROOT / "model" / "players"
FINAL_TEST = config.ROOT / "docs" / "player-test.json"
NAMES = {"min": "Minutes", "pts": "Points", "reb": "Rebounds", "ast": "Assists",
         "fg3m": "Threes made"}
WHO = ("Players who took the court, had played at least 3 games and averaged at least 10 minutes. "
       "This measures the stat line of someone who plays, not whether they will play.")

_ROWS: pd.DataFrame | None = None


def _load(rows: pd.DataFrame) -> None:
    global _ROWS
    _ROWS = rows


def _one(season: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    r = _ROWS
    model = PlayerModel().fit(r[r["season"].between(season - YEARS, season - 1)])
    now = r[r["season"] == season].reset_index(drop=True)
    return model.predict(now), now


def walk_forward(rows: pd.DataFrame, seasons: list[int]) -> dict[int, tuple]:
    with ProcessPoolExecutor(min(3, len(seasons)), initializer=_load, initargs=(rows,)) as pool:
        return dict(zip(seasons, pool.map(_one, seasons), strict=True))


def learn_ranges(parts: list[tuple]) -> PlayerModel:
    return PlayerModel().calibrate(pd.concat([p for p, _ in parts], ignore_index=True),
                                   pd.concat([r for _, r in parts], ignore_index=True))


def compare(p: pd.DataFrame, r: pd.DataFrame, ranges: pd.DataFrame) -> dict:
    keep = ((r["actual_min"] > 0) & (r["n"] >= 3) & (r["avg_min"] >= 10)).to_numpy()
    out = {}
    for s in SHOWN:
        real = r[f"actual_{s}"][keep]
        out[NAMES[s]] = {
            "the model": round((p[s][keep] - real).abs().mean(), 3),
            "season average": round((r[f"avg_{s}"][keep] - real).abs().mean(), 3),
            "last 5 games": round((r[f"last5_{s}"][keep] - real).abs().mean(), 3),
            "inside range %": round(100 * real.between(
                ranges[f"{s}_low"][keep], ranges[f"{s}_high"][keep]).mean(), 1)}
    return {"players": int(keep.sum()), "stats": out}


def rows_for(tables: dict[str, pd.DataFrame], features: pd.DataFrame, last: int) -> pd.DataFrame:
    done = features[features["status"] == "final"]
    return add_context(build_player_rows(tables, list(range(FIRST, last + 1))), done)


def run(tables: dict[str, pd.DataFrame], features: pd.DataFrame, open_test: bool) -> str:
    if open_test and FINAL_TEST.exists():
        raise SystemExit(f"{FINAL_TEST.name} already exists: the final test is only run once.")
    last = TEST if open_test else VALIDATE
    rows = rows_for(tables, features, last)
    parts = walk_forward(rows, list(range(VALIDATE - 2, last + 1)))

    def result(season: int) -> dict:
        ranges = learn_ranges([parts[season - 2], parts[season - 1]]
                              if season - 2 in parts else [parts[season - 1]])
        return compare(*parts[season], ranges.ranges(parts[season][0]))

    if open_test:
        FINAL_TEST.write_text(json.dumps(
            {"opened": datetime.now(UTC).isoformat(timespec="seconds"), "season": TEST,
             **result(TEST)}, indent=1) + "\n")
    text = ["# Player stat lines", "",
            f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. **Backtests, not live results.** "
            "Average miss per player and game; lower is better.", "", WHO, ""]
    shown = [("Validation: 2024-25", result(VALIDATE))]
    if FINAL_TEST.exists():
        saved = json.loads(FINAL_TEST.read_text())
        shown.append((f"Final test: 2025-26 (opened once, {saved['opened'][:10]})", saved))
    for title, r in shown:
        text += [f"## {title}", "", f"{r['players']:,} player games.", "",
                 _markdown(pd.DataFrame(r["stats"]).T.rename_axis("stat")), ""]
        text += [r["note"], ""] if "note" in r else []
    text += ["Ranges are meant to hold 80% of results. Rebounds, assists and threes are small "
             "whole numbers, so their ranges cannot land on exactly 80%.", "",
             "A projected-lineup value built from this model was also tried in the score model. "
             "It did not improve 2018-19 to 2024-25, so scores do not use it.", "",
            "## Do players and injuries make the spread better?", "",
            "Studied once, by hand, on 2019-20 to 2024-25 (not recomputed by this command).", "",
            "- Regulars who missed the last game are already part of the score model. That lowers "
            "the average miss from 8.876 to 8.868 points: real, but small.",
            "- When someone averaging 24+ minutes sits unexpectedly, their team finishes about "
            "1.4 points worse than predicted. That happens in about 1 game in 8. Correcting for "
            "it cut the miss in those games by 0.05 to 0.10 points. This looks at who really "
            "played, so it is the most that perfect news could add, not a model result.",
            "- Points lost to players already missing were tried as an extra input. No gain on "
            "2018-19 to 2023-24, so not used.", ""]
    (config.ROOT / "docs" / "players.md").write_text("\n".join(text))
    return "\n".join(text)


def train(tables: dict[str, pd.DataFrame], features: pd.DataFrame) -> PlayerModel:
    last = config.current_season() - 1
    rows = rows_for(tables, features, last)
    parts = walk_forward(rows, [last - 1, last])
    model = PlayerModel().fit(rows[rows["season"] > last - YEARS])
    model.noise = learn_ranges(list(parts.values())).noise
    model.version = f"players-{datetime.now(UTC):%Y%m%d}"
    model.save(FOLDER)
    return model
