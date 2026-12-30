"""Train the published game model on every finished season."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from pipeline import config
from pipeline.evaluate import backtest as bt
from pipeline.evaluate.report import CHOSEN, TREE_WEIGHT, line_margin
from pipeline.models import cover
from pipeline.models.game import GameModel

FOLDER = config.ROOT / "model" / "game"


def train(features: pd.DataFrame, lines: pd.DataFrame) -> GameModel:
    last = config.current_season() - 1
    f = bt.finished(features, last)
    # The size of typical misses comes from walk-forward forecasts, not from fitted games.
    p = bt.walk_forward(f, {"m": CHOSEN}, list(range(bt.WARM_UP, last + 1)), (TREE_WEIGHT,))
    model = GameModel(CHOSEN, TREE_WEIGHT).fit(f)
    model.calibrate(p, f.loc[p.index])
    model.version = f"game-{datetime.now(UTC):%Y%m%d}"
    model.save(FOLDER)
    past = bt.add_probability(p.drop(columns="config"), f)
    cover.save(cover.fit(past, line_margin(lines, f)["margin"]), FOLDER)
    return model
