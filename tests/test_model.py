"""Forecasts must agree with themselves, be reproducible, and only be logged before tip-off."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from pipeline.evaluate.metrics import calibration, score
from pipeline.export import live
from pipeline.features.context import apply_overrides
from pipeline.models.game import (
    GameModel,
    MissingInputs,
    columns_for,
    forecast,
    simulate,
    summarise,
    targets,
)


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(3)
    groups = ["ratings", "luck"]
    n = 1500
    f = pd.DataFrame({c: rng.normal(size=n) for c in columns_for(groups)})
    f["games_min"] = rng.integers(0, 20, n)
    margin = 8 * f["base_margin"] + 5 + rng.normal(0, 11, n)
    total = 142 + 6 * f["base_total"] + rng.normal(0, 16, n)
    f["home_score"], f["away_score"] = (total + margin) / 2, (total - margin) / 2
    f["game_id"], f["date"] = np.arange(n), pd.Timestamp("2026-01-01")
    return groups, f


@pytest.fixture(scope="module")
def model(data):
    groups, f = data
    m = GameModel(groups, tree_weight=0.0).fit(f)
    return m.calibrate(m.predict(f), f)


def test_every_number_comes_from_the_same_simulated_games(model, data):
    p = forecast(model, data[1].head(50))
    assert np.allclose(p["home_score"] - p["away_score"], p["margin"])
    assert np.allclose(p["home_score"] + p["away_score"], p["total"])
    clear = p[p["margin"].abs() > 0.5]
    assert ((clear["margin"] > 0) == (clear["home_win"] > 0.5)).all()


def test_simulation_matches_its_inputs_and_never_ties():
    home, away = simulate(6.0, 150.0, 11.0, 17.0, seed=1)
    assert len(home) == 10_000 and (home != away).all()
    s = summarise(home, away)
    assert s["margin"] == pytest.approx(6.0, abs=0.15)
    assert s["total"] == pytest.approx(150.0, abs=0.2)
    assert s["home_win"] == pytest.approx(0.707, abs=0.02)


def test_same_game_gives_the_same_forecast():
    first, second = simulate(3, 140, 11, 16, seed=9), simulate(3, 140, 11, 16, seed=9)
    assert (first[0] == second[0]).all() and (first[1] == second[1]).all()


def test_spread_is_learned_from_the_data(model):
    assert np.exp(model.spread["margin_base"]) == pytest.approx(11, rel=0.1)
    assert np.exp(model.spread["total_base"]) == pytest.approx(16, rel=0.1)


def test_saving_and_loading_changes_nothing(tmp_path, data):
    groups, f = data
    m = GameModel(groups, tree_weight=0.5).fit(f)
    m.save(tmp_path)
    pd.testing.assert_frame_equal(m.predict(f), GameModel.load(tmp_path).predict(f))


def test_scoring_rules():
    frame = pd.DataFrame({"home_win": [0.8, 0.3], "margin": [5.0, -2.0], "total": [140.0, 150.0],
                          "actual_margin": [3.0, 4.0], "actual_total": [150.0, 150.0]})
    s = score(frame)
    assert s["margin_error"] == 4.0 and s["total_error"] == 5.0
    assert s["picked_winner_%"] == 50.0
    assert s["brier"] == pytest.approx((0.04 + 0.49) / 2)
    assert s["log_loss"] == pytest.approx(-(np.log(0.8) + np.log(0.3)) / 2)


def test_calibration_uses_the_favourites_side():
    table = calibration(np.array([0.05, 0.95]), np.array([False, True]))
    assert table["happened"].tolist() == [1.0] and table["games"].tolist() == [2]


NOW = datetime(2027, 1, 5, 23, 0, tzinfo=UTC)  # 6 pm Eastern


@pytest.mark.parametrize(("tip", "known", "date", "status", "allowed"), [
    ("2027-01-06T00:00Z", True, "2027-01-05", "scheduled", True),
    ("2027-01-05T23:03Z", True, "2027-01-05", "scheduled", False),  # about to start
    ("2027-01-05T22:00Z", True, "2027-01-05", "scheduled", False),  # already started
    ("2027-01-05T05:00Z", False, "2027-01-05", "scheduled", False),  # today, time unknown
    ("2027-01-06T05:00Z", False, "2027-01-06", "scheduled", True),  # tomorrow, time unknown
    ("2027-01-06T00:00Z", True, "2027-01-05", "in_progress", False),
])
def test_only_games_that_have_not_started_are_logged(tip, known, date, status, allowed):
    f = pd.DataFrame({"tip_utc": [pd.Timestamp(tip)], "tip_known": [known],
                      "date": [pd.Timestamp(date)], "status": [status]})
    assert live.predictable(f, NOW).tolist() == [allowed]


def test_log_files_cannot_be_overwritten(tmp_path):
    rows = [{"logged_at": NOW.isoformat(), "game_id": 1, "tip_utc": None}]
    live.write_log(rows, tmp_path)
    with pytest.raises(FileExistsError):
        live.write_log(rows, tmp_path)


def test_official_prediction_is_the_last_before_the_real_tip():
    log = pd.DataFrame({
        "game_id": [1, 1, 1], "home_win": [0.5, 0.6, 0.9],
        "logged_at": pd.to_datetime(["2027-01-05T14:00Z", "2027-01-05T20:00Z",
                                     "2027-01-06T01:00Z"])})
    games = pd.DataFrame({"game_id": [1], "tip_utc": [pd.Timestamp("2027-01-06T00:00Z")],
                          "date": [pd.Timestamp("2027-01-05")]})
    assert live.official(log, games)["home_win"].tolist() == [0.6]


def test_a_prediction_with_missing_inputs_never_replaces_a_complete_one():
    log = pd.DataFrame({
        "game_id": [1, 1, 2], "home_win": [0.5, 0.9, 0.7],
        "logged_at": pd.to_datetime(["2027-01-05T14:00Z", "2027-01-05T20:00Z",
                                     "2027-01-05T20:00Z"]),
        "inputs": [{"torvik_margin": 1.0}, {"torvik_margin": None}, {"torvik_margin": None}]})
    assert live.newest(log).set_index("game_id")["home_win"].to_dict() == {1: 0.5, 2: 0.7}


def overrides(status, player="A Star"):
    return pd.DataFrame({"game_date": [pd.Timestamp("2027-01-05")], "team": ["Duke"],
                         "player": [player], "status": [status]})


@pytest.mark.parametrize(("status", "last", "expected"), [
    ("out", 30, 0.15), ("out", 0, 0.0), ("available", 0, -0.075), ("questionable", 30, 0.0)])
def test_manual_overrides_change_the_missing_minutes(status, last, expected):
    f = pd.DataFrame({"date": [pd.Timestamp("2027-01-05")], "season": [2027], "home_id": [99],
                      "away_id": [150], "missing_diff": [0.0], "missing_sum": [0.0]})
    games = pd.DataFrame({"team_id": 150, "season": 2027, "player": "A Star", "game_id": [1, 2],
                          "date": pd.to_datetime(["2026-12-28", "2027-01-01"]),
                          "min": [30.0, float(last)]})
    out = apply_overrides(f, games, overrides(status))
    assert out["missing_sum"][0] == pytest.approx(expected)
    assert out["missing_diff"][0] == pytest.approx(-expected)  # Duke is the away team
    with pytest.raises(ValueError, match="Nobody"):
        apply_overrides(f, games, overrides("out", "Nobody"))


def test_targets():
    f = pd.DataFrame({"home_score": [80], "away_score": [70]})
    assert targets(f).iloc[0].tolist() == [10.0, 150.0]


def test_a_missing_input_stops_predictions(model, data):
    f = data[1].copy()
    f.loc[0, "base_margin"] = np.nan  # a single gap is normal
    model.check_inputs(f)
    with pytest.raises(MissingInputs, match="base_margin"):
        model.check_inputs(f.assign(base_margin=np.nan))
