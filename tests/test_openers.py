"""The paper test: picks are final, made before tip-off, and graded at prices really seen."""

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from pipeline.evaluate import openers
from pipeline.teams import TeamTable

NOW = datetime(2026, 12, 31, 1, 34, tzinfo=UTC)
TIP = datetime(2027, 1, 1, 0, 0, tzinfo=UTC)
TEAMS = TeamTable.read()
HOME, AWAY = TEAMS.teams.iloc[0], TEAMS.teams.iloc[1]


def predictions(margin=8.0):
    return pd.DataFrame([{
        "game_id": 1, "logged_at": pd.Timestamp(NOW - timedelta(hours=5)), "date": "2026-12-31",
        "tip_utc": pd.Timestamp(TIP), "home": "Home", "away": "Away", "margin": margin,
        "sd_margin": 11.0, "home_id": HOME["team_id"], "away_id": AWAY["team_id"]}])


def raw(spread, now=NOW, swapped=False):
    a, b = (AWAY, HOME) if swapped else (HOME, AWAY)
    return pd.DataFrame([{
        "cbbd_game_id": 9, "season": 2027, "start_utc": pd.Timestamp(TIP), "provider": "A",
        "home_cbbd_id": a["cbbd_id"], "away_cbbd_id": b["cbbd_id"], "spread": spread, "total": 140,
        "home_moneyline": None, "away_moneyline": None, "spread_open": spread, "total_open": 140,
        "seen_at": now.isoformat()}])


def games(status="final", home=80, away=76):
    return pd.DataFrame([{"game_id": 1, "tip_utc": pd.Timestamp(TIP), "status": status,
                          "home_score": home, "away_score": away}])


def log(*spreads, first_margin=8.0):
    rows, seen = [], set()
    for i, s in enumerate(spreads):
        now = NOW + timedelta(hours=3 * i)
        rows += openers.look(predictions(first_margin), raw(s, now), now, 0.36, seen, TEAMS)
        seen.add(1)
    d = pd.DataFrame(rows)
    d["logged_at"] = pd.to_datetime(d["logged_at"], utc=True)
    return d


def test_the_pick_is_made_once_and_graded_at_each_price():
    looks = log(-3.5, -4.5, -5.5)
    assert looks["first"].tolist() == [True, False, False]
    assert looks["pick"].notna().tolist() == [True, False, False]
    r = openers.results(looks, games()).iloc[0]  # the home team wins by 4
    assert (r["spread"], r["next_spread"], r["last_spread"], r["gained"]) == (-3.5, -4.5, -5.5, 2.0)
    s = openers.summary(openers.results(looks, games()))
    assert (s["first_price"]["won"], s["one_look_later"]["lost"], s["still_there"]) == (1, 1, 0.0)


def test_a_game_passed_over_at_first_sight_is_never_picked_later():
    looks = log(-8.0, -1.0)
    assert looks["pick"].isna().all() and openers.results(looks, games()).empty


def test_the_away_side_and_a_source_with_teams_swapped():
    looks = log(-14.5, -13.5)
    r = openers.results(looks, games()).iloc[0]
    assert (r["side"], r["spread"], r["next_spread"], r["gained"]) == ("Away", 14.5, 13.5, 1.0)
    row = openers.look(predictions(), raw(3.5, swapped=True), NOW, 0.36, set(), TEAMS)[0]
    assert row["low"] == 3.5  # their home team is our away team


def test_nothing_is_saved_or_counted_after_tip_off():
    late = TIP + timedelta(minutes=1)
    assert openers.look(predictions(), raw(-3.5), late, 0.36, set(), TEAMS) == []
    looks = log(-3.5)
    moved = games().assign(tip_utc=pd.Timestamp(NOW - timedelta(minutes=1)))  # really began earlier
    assert openers.results(looks, moved).empty


def test_a_forecast_from_the_future_is_not_used():
    p = predictions()
    p["logged_at"] = pd.Timestamp(NOW + timedelta(hours=1))
    assert openers.look(p, raw(-3.5), NOW, 0.36, set(), TEAMS) == []


def test_files_are_never_overwritten(tmp_path):
    rows = openers.look(predictions(), raw(-3.5), NOW, 0.36, set(), TEAMS)
    openers.write(rows, tmp_path)
    with pytest.raises(FileExistsError):
        openers.write(rows, tmp_path)
    assert len(openers.read(tmp_path)) == 1


def test_no_verdict_before_enough_picks():
    base = {"finished": 299, "one_look_later": {"win_rate": 0.6}, "points_gained": 1.0,
            "points_error": 0.2}
    assert openers.verdict(base).startswith("Too early")
    assert openers.verdict(base | {"finished": 300}).startswith("Passed")
    assert openers.verdict(base | {"finished": 300, "points_gained": 0.1}).startswith("Failed")
    assert openers.verdict(base | {"finished": 300, "one_look_later": {"win_rate": 0.51}}
                           ).startswith("Failed")
