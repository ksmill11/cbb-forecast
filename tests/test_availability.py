import json
from types import SimpleNamespace

import pandas as pd
import requests

from pipeline.sources.availability import Availability, combine, parse_hdi, parse_sun_belt
from pipeline.sources.overrides import COLUMNS

DAY = pd.Timestamp("2026-12-31")
SUN = {"games": [{"dateISO": "2026-12-31", "updatedAtUTC": "2026-12-30T23:05:01Z",
                  "home": {"name": "App State", "players": [
                      {"name": "José Smith Jr.", "position": "Guard", "status": "Out for Season"}]},
                  "away": {"name": "Troy", "players": []}}]}


def hdi(initial, game_day, date="Thu, 31 Dec 2026 00:00:00 GMT", team="Drake"):
    return {"data": [{"Week": date, "TeamDisplay": team, "Player": "Al Jones",
                      "Initial": initial, "Game Day": game_day}]}


def players(*rows):
    return pd.DataFrame(rows, columns=["team_id", "player"]).assign(season=2027)


NONE = pd.DataFrame(columns=COLUMNS)
SQUAD = players((2026, "Jose Smith"), (2181, "Al Jones"))


def test_names_match_despite_accents_and_suffixes():
    r = combine(NONE, parse_sun_belt(SUN), SQUAD, DAY).iloc[0]
    assert (r["team"], r["player"], r["status"]) == ("App State", "Jose Smith", "out")


def test_the_game_day_status_replaces_the_first_one():
    assert parse_hdi(hdi("Available", "Out"))["status"].tolist() == ["out"]
    assert parse_hdi(hdi("Doubtful", None))["status"].tolist() == ["doubtful"]
    assert parse_hdi(hdi("Out", "Game Time Decision"))["status"].tolist() == ["questionable"]
    assert parse_hdi({"data": None}).empty


def test_manual_entries_win_and_past_games_are_ignored():
    manual = pd.DataFrame([[DAY, "Drake", "Al Jones", "available", None, None]], columns=COLUMNS)
    assert combine(manual, parse_hdi(hdi("Out", None)), SQUAD, DAY)["status"].tolist() == [
        "available"]
    old = parse_hdi(hdi("Out", "Out", "Tue, 29 Dec 2026 00:00:00 GMT"))
    assert combine(NONE, old, SQUAD, DAY).empty


def test_surprises_warn_but_do_not_stop_the_run(capsys):
    assert combine(NONE, parse_hdi(hdi("Out", None, team="Nowhere Tech")), SQUAD, DAY).empty
    assert parse_hdi(hdi("Suspended?", None)).empty
    assert capsys.readouterr().out.count("::warning::") == 2


def test_one_failing_source_does_not_lose_the_others(tmp_path):
    def get(url, **_):
        return SimpleNamespace(status_code=200, content=json.dumps(SUN).encode(), headers={},
                               raise_for_status=lambda: None)

    def post(url, **_):
        raise requests.ConnectionError("down")

    source = Availability(tmp_path, SimpleNamespace(headers={}, get=get, post=post))
    source.retries, source.min_interval = 1, 0
    assert source.reports()["team"].tolist() == ["App State"]
