"""Tables: team matching, awkward games, and dates that keep the future out."""

import pandas as pd
import pytest

from pipeline import build
from pipeline.sources.cbbd import flatten_games, flatten_lines
from pipeline.teams import TeamTable, UnmatchedTeam, build_team_table

TODAY = pd.Timestamp("2027-01-10")


@pytest.fixture
def teams():
    return TeamTable(
        pd.DataFrame({"team_id": [1, 2, 3], "cbbd_id": [11, 12, 13],
                      "name": ["One", "Two", "Three"], "abbreviation": ["A", "B", "C"]}),
        pd.DataFrame({"source": "torvik", "source_name": ["One", "Two", "Old Two"],
                      "team_id": [1, 2, 2]}),
    )


def schedule(**changes):
    row = {
        "game_id": 100, "season": 2027, "game_date": "2027-01-05", "date": "2027-01-06T00:00Z",
        "time_valid": True, "status_type_name": "STATUS_FINAL", "season_type": 2,
        "neutral_site": False, "conference_competition": True, "home_id": 1, "away_id": 2,
        "home_location": "One", "away_location": "Two",
        "home_score": 80, "away_score": 70, "status_period": 2, "format_regulation_periods": 2,
        "venue_id": 5, "venue_address_city": "X", "venue_address_state": "Y",
        "notes_headline": None,
    }
    return pd.DataFrame([row | changes])


def games(**changes):
    return build.games_table(schedule(**changes), {2027: {1, 2}}, TODAY)


def test_results_become_usable_the_next_day():
    row = games().iloc[0]
    assert row["date"] == pd.Timestamp("2027-01-05")  # US Eastern date, not the UTC one
    assert row["as_of"] == pd.Timestamp("2027-01-06")


def test_unfinished_games_carry_no_score():
    row = games(status_type_name="STATUS_POSTPONED", home_score=0, away_score=0).iloc[0]
    assert row["status"] == "postponed" and pd.isna(row["home_score"])


def test_old_scheduled_game_is_marked_unreported():
    assert games(status_type_name="STATUS_SCHEDULED")["status"][0] == "unreported"
    assert games(status_type_name="STATUS_SCHEDULED", game_date="2027-01-10")["status"][
        0] == "scheduled"


@pytest.mark.parametrize(("period", "regulation", "expected"), [(2, 2, 0), (4, 2, 2), (5, 4, 1)])
def test_overtime_count(period, regulation, expected):
    row = games(status_period=period, format_regulation_periods=regulation).iloc[0]
    assert row["overtimes"] == expected


def test_opponent_outside_division_one_is_flagged_and_undecided_teams_are_dropped():
    row = games(away_id=999).iloc[0]
    assert row["home_d1"] and not row["away_d1"]
    assert games(away_id=-2).empty


def test_unknown_team_name_stops_the_build(teams):
    assert teams.match_names("torvik", pd.Series(["Old Two"])).tolist() == [2]
    with pytest.raises(UnmatchedTeam, match="Mystery"):
        teams.match_names("torvik", pd.Series(["One", "Mystery"]))


def test_one_name_cannot_mean_two_teams(teams):
    clash = pd.concat([teams.names, pd.DataFrame(
        {"source": ["torvik"], "source_name": ["One"], "team_id": [2]})])
    with pytest.raises(ValueError, match="ambiguous"):
        TeamTable(teams.teams, clash)


def test_alias_must_point_at_a_real_team():
    seasons = pd.DataFrame({"season": [2027], "espn_id": [1], "cbbd_id": [11],
                            "school": ["One"], "abbreviation": ["A"]})
    crosswalk = pd.DataFrame({"espn_team_id": [1], "bart_team": ["One"]})
    alias = pd.DataFrame({"source": ["torvik"], "source_name": ["Uno"], "team_id": [404]})
    with pytest.raises(UnmatchedTeam, match="404"):
        build_team_table(seasons, crosswalk, alias)


def test_division_one_check_allows_occasional_opponents_only():
    def played(times):
        return pd.concat([schedule(home_id=9)] * times)

    build.check_division_one(played(2), {1, 2}, {1, 2, 9}, 2027)
    with pytest.raises(UnmatchedTeam):
        build.check_division_one(played(20), {1, 2}, {1, 2, 9}, 2027)


def api_line(home, away, start="2027-01-06T00:00:00Z"):
    return flatten_lines([{
        "gameId": 7, "season": 2027, "startDate": start, "homeTeamId": home, "awayTeamId": away,
        "lines": [{"provider": "p", "spread": -4.5, "overUnder": 140, "homeMoneyline": -200,
                   "awayMoneyline": 170, "spreadOpen": None, "overUnderOpen": None}],
    }])


def test_line_is_flipped_when_the_source_swaps_home_and_away(teams):
    same = build.lines_table(api_line(11, 12), games(), teams).iloc[0]
    swapped = build.lines_table(api_line(12, 11), games(), teams).iloc[0]
    assert (same["spread"], same["home_moneyline"]) == (-4.5, -200)
    assert (swapped["spread"], swapped["home_moneyline"]) == (4.5, 170)
    assert same["total"] == swapped["total"] == 140


def test_line_for_another_meeting_of_the_same_teams_is_not_used(teams):
    assert build.lines_table(api_line(11, 12, "2027-02-20T00:00:00Z"), games(), teams).empty


def test_missing_finished_game_is_added_once(teams):
    def api(game_id):
        return flatten_games([{
            "sourceId": str(game_id), "season": 2027, "startDate": "2027-01-04T01:00:00Z",
            "status": "final", "neutralSite": True, "conferenceGame": False,
            "seasonType": "regular", "homeTeamId": 11, "awayTeamId": 13, "homePoints": 90,
            "awayPoints": 88, "homePeriodPoints": [40, 40, 10], "city": "X", "state": "Y",
        }])

    out = build.add_missing_games(games(), api(555), teams)
    added = out[out["game_id"] == 555].iloc[0]
    assert len(out) == 2 and added["overtimes"] == 1
    assert (added["home_name"], added["away_name"]) == ("One", "Three")
    assert added["date"] == pd.Timestamp("2027-01-03")  # Eastern date
    assert added["as_of"] == pd.Timestamp("2027-01-04")
    assert len(build.add_missing_games(games(), api(100), teams)) == 1
