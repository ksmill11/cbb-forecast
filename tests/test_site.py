"""The website files must be valid, show only predictions made in time, and match the record."""

import json

import numpy as np
import pandas as pd

from pipeline.export import site
from pipeline.export.live import still_suggested
from pipeline.models import cover

NOW = pd.Timestamp("2027-01-06T14:00Z")
TIP = pd.Timestamp("2027-01-06T00:00Z")  # 7 pm Eastern on January 5


def prediction(game, logged, chance, suggestion=None, line=5.0):
    return {"game_id": game, "logged_at": pd.Timestamp(logged), "date": "2027-01-05",
            "tip_utc": TIP, "home": "Home", "away": "Away", "home_id": 1, "away_id": 2,
            "neutral": False, "home_score": 75.0, "away_score": 66.0, "margin": 9.0,
            "total": 141.0, "home_win": 0.8, "sd_margin": 11.0, "line": {"margin": line},
            "margin_gap": 9 - line, "cover_chance": chance, "suggestion": suggestion,
            "model": "m", "margin_range": [-5.0, 23.0], "total_range": [120.0, 162.0],
            "reasons": []}


def tables():
    games = pd.DataFrame([{"game_id": 1, "tip_utc": TIP, "tip_known": True, "season": 2027,
                           "date": pd.Timestamp("2027-01-05"), "status": "final",
                           "home_score": 76, "away_score": 70}])
    return {"games": games}


SUGGESTED = {"side": "Home", "home_side": True, "spread": -5.0, "gap": 4.0, "chance": 0.545}


def log():
    return pd.DataFrame([
        prediction(1, "2027-01-05T14:00Z", 0.545, SUGGESTED),
        prediction(1, "2027-01-05T21:00Z", 0.51, line=7.0),
        prediction(1, "2027-01-06T01:00Z", 0.60, line=1.0)])  # after tip-off: must be ignored


def test_page_shows_the_last_prediction_before_tip_and_the_first_suggestion():
    [game] = site.games_file(log(), tables()["games"], NOW)
    assert game["logged_at"] == pd.Timestamp("2027-01-05T21:00Z")
    assert game["suggestion"] == SUGGESTED and game["final"] == [76, 70]


def test_profit_counts_a_suggestion_at_its_own_line():
    # Home won by 6: that covers the suggested 5, but not the later line of 7.
    [row] = site.live_file(log(), tables())
    assert (row["won"], row["chance"]) == (1, 0.545)


def test_files_are_valid_without_any_log(tmp_path, monkeypatch):
    monkeypatch.setattr(site, "RATINGS", tmp_path / "missing.parquet")
    empty = tables()["games"].assign(status="scheduled")
    empty["home_score"] = empty["away_score"] = pd.NA
    finals = pd.concat([tables()["games"], empty.assign(game_id=2)])
    site.run(pd.DataFrame(), {"games": finals}, tmp_path, NOW.to_pydatetime())
    assert json.loads((tmp_path / "games.json").read_text()) == []
    assert "NaN" not in (tmp_path / "report.json").read_text()


def test_backtest_file_keeps_ties_and_exact_chances():
    d = pd.DataFrame({"market": "Spread", "line": "opening line", "season": 2026, "gap": 2.0,
                      "date": pd.to_datetime(["2025-11-03", "2025-11-05", "2025-11-05"]),
                      "chance": [0.52379, 0.52384000, 0.6], "won": [1.0, 0.0, np.nan]})
    bets = site.backtest_file(d)["opening"]["2026"]["bets"]
    assert bets == [[0, 52379000, 1], [2, 52384000, 0], [2, 60000000, None]]
    assert [b[1] / 1e8 > cover.BREAK_EVEN for b in bets] == [False, True, True]


def test_defense_is_shown_as_higher_is_better():
    r = pd.DataFrame({"season": 2027, "as_of": pd.Timestamp("2027-01-01"), "team_id": [1, 2],
                      "games": 10, "eff_o": [5.0, 5.0], "eff_d": [8.0, -8.0], "pace_o": 0.0,
                      "pace_d": 0.0})
    teams = pd.DataFrame({"season": 2027, "team_id": [1, 2], "conference": "X"})
    out = site.ratings_file(r, teams, pd.Series({1: "Leaky", 2: "Stingy"}))
    assert [(t["team"], t["defense"]) for t in out] == [("Stingy", 8.0), ("Leaky", -8.0)]


def test_a_suggestion_is_withdrawn_when_the_newest_numbers_no_longer_back_it():
    pick = {"home_side": True}
    assert still_suggested(pick, 0.53, 3.0)
    assert not still_suggested(pick, 0.51, 3.0)
    assert not still_suggested(pick, 0.53, -3.0)
    assert not still_suggested(None, 0.53, 3.0)
    assert not still_suggested(pick, None, None)
