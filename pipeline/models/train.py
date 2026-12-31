"""Train the published game model, and relearn it every week during the season.

Older seasons count 20% less for each year that has passed, and this season's finished games count
in full. That recipe was chosen on 2018-19 to 2023-24. Each week it is replayed over the season so
far. If it has done worse than leaving the model alone since opening day, the model is left alone.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.evaluate import backtest as bt
from pipeline.evaluate.report import CHOSEN, TREE_WEIGHT, line_margin
from pipeline.models import cover
from pipeline.models.game import GameModel, Linear, columns_for, targets

FOLDER = config.ROOT / "model" / "game"
HISTORY = config.ROOT / "model" / "history.jsonl"
FADE = 0.8  # what a game counts next to one played a season later
WEEK = 7


def learn(f: pd.DataFrame, season: int) -> dict[str, Linear]:
    """Learn from every game in `f`, as someone standing in `season` would weigh them."""
    y, columns = targets(f), columns_for(CHOSEN)
    weight = FADE ** (season - 1 - f["season"]).clip(lower=0).to_numpy(dtype=float)
    return {t: Linear(columns).fit(f, y[t], weight) for t in y}


def replay(f: pd.DataFrame, season: int) -> pd.DataFrame:
    """This season so far, week by week: relearning against leaving the model alone.

    Every week is predicted using only games from before that week began.
    """
    past, now = f[f["season"] < season], f[f["season"] == season]
    start = {t: m.predict(now) for t, m in learn(past, season).items()}
    out = targets(now).add_prefix("actual_").assign(
        date=now["date"], left_margin=start["margin"], left_total=start["total"])
    if now.empty:
        return out
    week = (now["date"] - now["date"].min()).dt.days // WEEK
    for w, games in now.groupby(week):
        known = pd.concat([past, now[week < w]])
        for t, m in learn(known, season).items():
            out.loc[games.index, f"weekly_{t}"] = m.predict(games)
    return out


def relearning_helps(r: pd.DataFrame) -> tuple[bool, dict]:
    def miss(kind: str) -> float:
        return float((r[f"{kind}_margin"] - r["actual_margin"]).abs().mean())

    if r.empty:
        return True, {"games": 0}
    left, weekly = miss("left"), miss("weekly")
    return weekly <= left, {"games": len(r), "miss_left_alone": round(left, 4),
                            "miss_weekly": round(weekly, 4)}


def train(features: pd.DataFrame, lines: pd.DataFrame) -> GameModel:
    season = config.current_season()
    f = bt.finished(features, season)
    GameModel(CHOSEN).check_inputs(f[f["season"] == f["season"].max()])
    past = f[f["season"] < season].reset_index(drop=True)
    better, facts = relearning_helps(replay(f, season))
    # The size of typical misses comes from walk-forward forecasts, not from fitted games.
    p = bt.walk_forward(past, {"m": CHOSEN}, list(range(bt.WARM_UP, season)), (TREE_WEIGHT,))
    used = f if better else past
    model = GameModel(CHOSEN, TREE_WEIGHT, linear=learn(used, season))
    model.calibrate(p, past.loc[p.index])
    model.trained_through = str(used["date"].max().date())
    model.version = f"game-{datetime.now(UTC):%Y%m%d%H%M}"
    checked = bt.add_probability(p.drop(columns="config"), past)
    slope = cover.fit(checked, line_margin(lines, past)["margin"])
    if not np.isfinite(slope):
        raise ValueError("could not learn the chance to cover")
    model.save(FOLDER)
    cover.save(slope, FOLDER)
    row = {"version": model.version, "trained_through": model.trained_through,
           "relearned": better, "season_so_far": facts, "slope": slope}
    with HISTORY.open("a") as handle:
        handle.write(json.dumps(row) + "\n")
    return model
