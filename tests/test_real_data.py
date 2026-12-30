"""Checks on the real tables. Skipped where the data has not been downloaded."""

import pandas as pd
import pytest

from pipeline import config, quality

NAMES = ["games", "team_games", "player_games", "team_seasons", "torvik", "lines"]
pytestmark = pytest.mark.skipif(
    not all((config.TABLES / f"{n}.parquet").exists() for n in NAMES),
    reason="run `python -m pipeline build` first",
)


@pytest.fixture(scope="module")
def tables():
    return {n: pd.read_parquet(config.TABLES / f"{n}.parquet") for n in NAMES}


def test_no_blocking_problems(tables):
    assert quality.problems(tables) == []


def test_box_scores_nearly_always_add_up(tables):
    checks = quality.box_checks(tables)
    assert checks["score_differs"].sum() == 0
    assert checks["player_points_differ"].sum() / checks["team_games"].sum() < 0.005


def test_box_scores_exist_for_nearly_every_game(tables):
    summary = quality.season_summary(tables)
    assert (summary["no_player_box"] / summary["finished"]).max() < 0.02
