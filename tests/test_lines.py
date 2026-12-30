"""The line is compared with a finished forecast, flagged at 2+ points, and graded honestly."""

import math

import numpy as np
import pandas as pd
import pytest

from pipeline.evaluate.grade import against_the_line, graded, suggestion_record
from pipeline.export import live
from pipeline.export.live import compare_with_line, current_lines, suggest, write_log
from pipeline.models import cover
from pipeline.models.game import GameModel, columns_for
from pipeline.models.train import FOLDER


def lines(*spreads):
    return pd.DataFrame({"game_id": 1, "spread": spreads, "total": 140.0, "spread_open": -3.0,
                         "seen_at": "2027-01-05T14:00:00+00:00"})


def test_line_is_the_middle_of_the_books_from_the_home_side():
    line = current_lines(lines(-4.0, -4.5, -7.0)).loc[1]
    assert (line["low"], line["high"], line["open_margin"], line["books"]) == (4.5, 4.5, 3.0, 3)


def test_two_books_are_never_averaged_and_the_harder_spread_is_used():
    line = current_lines(lines(-2.5, -3.0)).loc[1]
    assert compare_with_line(6.0, 140, line)["line"]["margin"] == 3.0  # home side: lay 3
    assert compare_with_line(-1.0, 140, line)["line"]["margin"] == 2.5  # away side: take 2.5


@pytest.mark.parametrize(("margin", "gap", "flag"), [
    (6.5, 2.0, True), (6.4, 1.9, False), (2.5, -2.0, True), (4.5, 0.0, False)])
def test_two_point_flag(margin, gap, flag):
    out = compare_with_line(margin, 140.0, current_lines(lines(-4.5)).loc[1])
    assert out["margin_gap"] == gap and out["disagrees"] is flag


def test_no_line_means_no_flag():
    assert compare_with_line(5, 140, None) == {"line": None, "margin_gap": None,
                                               "disagrees": None}
    assert current_lines(None).empty


def result(margin, line, home, away, last_line=None):
    tip = pd.Timestamp("2027-01-05T23:00Z")
    log = pd.DataFrame([{"game_id": 1, "logged_at": tip - pd.Timedelta(hours=5), "home_win": 0.6,
                         "margin": margin, "total": 140.0, "home_score": 0, "away_score": 0,
                         "line": {"margin": line}}])
    games = pd.DataFrame([{"game_id": 1, "tip_utc": tip, "date": pd.Timestamp("2027-01-05"),
                           "status": "final", "home_score": home, "away_score": away}])
    return graded(log, {"games": games, "lines": lines(-(last_line or line))}).iloc[0]


def test_grading_against_the_line():
    assert result(8, 5, 80, 70)["covered"] == 1  # we liked the home side and it won by 10
    assert result(8, 5, 74, 70)["covered"] == 0  # it won, but by less than the line
    assert result(2, 5, 74, 70)["covered"] == 1  # we liked the away side
    assert np.isnan(result(8, 5, 75, 70)["covered"])  # landed exactly on the line
    assert result(8, 5, 80, 70, last_line=6)["line_moved_our_way"] == 1


def test_summary_separates_flagged_games():
    d = pd.DataFrame({"covered": [1.0, 0.0, 1.0, np.nan], "flagged": [True, True, False, False],
                      "line_moved_our_way": np.nan})
    table = against_the_line(d)
    assert table["games"].tolist() == [3, 2, 1]
    assert table.loc["2+ points from the line", "our side right %"] == 50.0


NOW = pd.Timestamp("2027-01-05T14:00Z")


def row(game, gap, line=5.0, logged=NOW):
    return {"game_id": game, "date": "2027-01-05", "home": "Home", "away": "Away",
            "neutral": False, "margin": line + gap, "margin_gap": gap, "disagrees": abs(gap) >= 2,
            "line": {"margin": line}, "sd_margin": 11.0,
            "logged_at": logged, "home_score": 0, "away_score": 0,
            "tip_utc": NOW + pd.Timedelta(hours=9)}


SLOPE = 0.5


def test_only_sides_better_than_break_even_are_suggested():
    rows = suggest([row(i, g) for i, g in enumerate([0, 1, 4, -5])], pd.DataFrame(), SLOPE)
    assert [r["game_id"] for r in rows if r["suggestion"]] == [2, 3]
    assert all(r["suggestion"]["chance"] > cover.BREAK_EVEN for r in rows if r["suggestion"])
    assert (rows[2]["suggestion"]["side"], rows[2]["suggestion"]["spread"]) == ("Home", -5.0)
    assert (rows[3]["suggestion"]["side"], rows[3]["suggestion"]["spread"]) == ("Away", 5.0)


def test_later_runs_cannot_replace_a_suggestion():
    first = suggest([row(i, 4) for i in range(4)], pd.DataFrame(), SLOPE)
    later = suggest([row(i, 9) for i in range(5)], pd.DataFrame(first), SLOPE)
    assert [r["game_id"] for r in later if r["suggestion"]] == [4]


def test_chance_to_cover_is_learned_from_results():
    rng = np.random.default_rng(1)
    gap = rng.normal(0, 3, 60_000)
    won = rng.random(60_000) < 1 / (1 + np.exp(-0.6 * np.abs(gap) / 11))
    p = pd.DataFrame({"season": 2024, "margin": gap, "sd_margin": 11.0,
                      "actual_margin": np.where(won, gap, -gap)})
    assert cover.fit(p, pd.Series(0.0, index=p.index)) == pytest.approx(0.6, abs=0.12)


@pytest.mark.parametrize(("gap", "home", "away", "expected"), [
    (4, 80, 70, "win"), (4, 74, 70, "loss"), (4, 75, 70, "tie"),
    (-4, 74, 70, "win"), (-4, 80, 70, "loss")])
def test_suggestions_are_graded_at_their_own_line(gap, home, away, expected):
    log = pd.DataFrame(suggest([row(1, gap)], pd.DataFrame(), SLOPE))
    games = pd.DataFrame([{"game_id": 1, "tip_utc": NOW + pd.Timedelta(hours=9),
                           "status": "final", "home_score": home, "away_score": away}])
    assert suggestion_record(log, games)["result"].tolist() == [expected]
    late = games.assign(tip_utc=NOW - pd.Timedelta(hours=1))
    assert suggestion_record(log, late).empty


def test_failed_write_leaves_no_file(tmp_path):
    with pytest.raises(TypeError):
        write_log([{"logged_at": NOW.isoformat(), "bad": np.bool_(True)}], tmp_path)
    assert not list(tmp_path.rglob("*.jsonl"))


def test_lines_change_the_suggestion_but_never_the_score(monkeypatch):
    teams = {"home_id": 1, "away_id": 2, "home_name": "Home", "away_name": "Away"}
    game = {"game_id": 1, "season": 2027, "date": pd.Timestamp("2027-01-05"), "tip_known": True,
            "tip_utc": NOW + pd.Timedelta(hours=9), "status": "scheduled", **teams}
    past = game | {"game_id": 2, "date": pd.Timestamp("2027-01-04"), "status": "final"}
    tables = {"games": pd.DataFrame([game, past]), "player_games": pd.DataFrame()}
    model = GameModel.load(FOLDER)
    features = pd.DataFrame([{c: 0.5 for c in columns_for(model.groups)} | {
        k: game[k] for k in ("game_id", "season", "date", "tip_utc", "status", "home_id",
                             "away_id")} | {"neutral": False, "games_min": 10}])
    monkeypatch.setattr(live, "build_features", lambda *a: (features, None))
    monkeypatch.setattr(live, "load_overrides", pd.DataFrame)

    def run(spread):
        extra = {} if spread is None else {"lines": lines(spread)}
        return suggest(live.predict(tables | extra, model, NOW.to_pydatetime()),
                       pd.DataFrame(), SLOPE)[0]

    plain, home, away = run(None), run(40.0), run(-40.0)
    from_line = {"line", "margin_gap", "disagrees", "suggestion", "cover_chance"}
    for other in (home, away):
        assert {k: v for k, v in other.items() if k not in from_line} == {
            k: v for k, v in plain.items() if k not in from_line}
    assert plain["suggestion"] is None
    assert home["suggestion"]["side"] == "Home" and away["suggestion"]["side"] == "Away"


def test_odds_at_the_line_match_the_chance_to_cover():
    odds = cover.odds(9.0, 4.5, 11.0, 0.53)
    at_line = 1 / (1 + math.exp((4.5 - odds["middle"]) / odds["width"]))
    assert at_line == pytest.approx(cover.chance(4.5, 11.0, 0.53), abs=1e-3)
