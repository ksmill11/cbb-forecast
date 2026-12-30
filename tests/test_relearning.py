"""Weekly relearning never sees the week it predicts, and steps aside when it does worse."""

import numpy as np
import pandas as pd
import pytest

from pipeline import build
from pipeline.evaluate.report import CHOSEN
from pipeline.models import cover
from pipeline.models.game import columns_for
from pipeline.models.train import learn, relearning_helps, replay


@pytest.fixture
def games():
    rng = np.random.default_rng(3)
    n = 1200
    f = pd.DataFrame(rng.normal(size=(n, len(columns_for(CHOSEN)))), columns=columns_for(CHOSEN))
    f["season"] = np.repeat([2024, 2025, 2026], n // 3)
    f["date"] = pd.to_datetime((f["season"] - 1).astype(str) + "-11-05") + pd.to_timedelta(
        np.tile(np.sort(rng.integers(0, 60, n // 3)), 3), "D")
    strength = np.where(f["season"] == 2026, 12, 4)  # the sport changed this season
    margin = strength * f["base_margin"] + rng.normal(0, 8, n)
    f["home_score"], f["away_score"] = (75 + margin / 2).round(), (75 - margin / 2).round()
    return f


def test_results_from_a_week_on_never_change_that_weeks_predictions(games):
    start = pd.Timestamp("2025-11-05")
    cut = start + pd.Timedelta(days=28)  # a week begins here
    first = games.loc[games["season"] == 2026, "date"].min()
    cut += first - start
    changed = games.copy()
    changed.loc[changed["date"] >= cut, "home_score"] += 40
    a, b = replay(games, 2026), replay(changed, 2026)
    same = a["date"] < cut + pd.Timedelta(days=7)
    columns = ["weekly_margin", "left_margin"]
    pd.testing.assert_frame_equal(a.loc[same, columns], b.loc[same, columns])
    assert not np.allclose(a.loc[~same, "weekly_margin"], b.loc[~same, "weekly_margin"])


def test_relearning_follows_a_season_that_changed(games):
    better, facts = relearning_helps(replay(games, 2026))
    assert better and facts["miss_weekly"] < facts["miss_left_alone"]


def test_the_model_is_left_alone_when_relearning_did_worse():
    r = pd.DataFrame({"actual_margin": [5.0, -3.0], "left_margin": [4.0, -2.0],
                      "weekly_margin": [9.0, 2.0]})
    assert relearning_helps(r)[0] is False
    assert relearning_helps(r.iloc[:0])[0] is True


def test_older_seasons_count_less(games):
    old, new = games["season"] == 2024, games["season"] == 2025
    two = games[old | new].copy()
    two.loc[old, "home_score"] += 10
    centre = learn(two, 2026)["margin"].intercept
    assert 10 * 0.8 / 1.8 == pytest.approx(centre, abs=1.0)


def test_neutral_spreads_are_dropped_only_where_the_source_is_unreliable():
    lines = pd.DataFrame({"game_id": [1, 2, 3], "season": [2026, 2026, 2027],
                          "spread": [-5.0, -5.0, -5.0], "spread_open": -4.0, "total": 140.0,
                          "home_moneyline": -200.0, "away_moneyline": 170.0})
    games = pd.DataFrame({"game_id": [1, 2, 3], "neutral": [True, False, True]})
    out = build.drop_unreliable_spreads(lines, games)
    assert out["spread"].isna().tolist() == [True, False, False]
    assert out["total"].notna().all()


def test_a_line_that_looks_reversed_is_noticed():
    assert cover.looks_backwards(13.1, -15.0)
    assert not cover.looks_backwards(13.1, 9.0)
    assert not cover.looks_backwards(2.0, -4.0)
