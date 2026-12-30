"""The most important test: nothing on or after date D may change the features for D."""

import numpy as np
import pandas as pd
import pytest

from pipeline import config
from pipeline.features import context
from pipeline.features.build import build_features

FACTS = ["game_id", "season", "date", "tip_utc", "status", "home_score", "away_score"]
BOX = ["fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk", "pf",
       "tov"]


def league(seed=0, teams=12, rounds=16):
    """A small invented league: two seasons, everyone playing about twice a week."""
    rng = np.random.default_rng(seed)
    ids = np.arange(1, teams + 1)
    games, team_rows, players, rim, torvik = [], [], [], [], []
    number = 1000
    for season in (2015, 2016):
        for r in range(rounds):
            date = pd.Timestamp(f"{season - 1}-11-15") + pd.Timedelta(days=3 * r)
            order = rng.permutation(ids)
            for home, away in zip(order[::2], order[1::2], strict=True):
                number += 1
                scores = rng.integers(55, 95, 2)
                scores[1] += scores[0] == scores[1]
                games.append({
                    "game_id": number, "season": season, "date": date,
                    "as_of": date + pd.Timedelta(days=1), "tip_utc": date.tz_localize("UTC"),
                    "status": "final", "postseason": False, "neutral": bool(rng.random() < 0.1),
                    "conference_game": True, "home_id": home, "away_id": away,
                    "home_score": scores[0], "away_score": scores[1], "overtimes": 0,
                    "home_d1": True, "away_d1": True, "venue_city": "Denver",
                    "venue_state": "CO"})
                for t, o, pts, opp in ((home, away, *scores), (away, home, *scores[::-1])):
                    box = dict(zip(BOX, (27, 58, 8, 22, 14, 20, 10, 24, 14, 7, 3, 17, 12),
                                   strict=True))
                    box = {k: float(v + rng.integers(0, 4)) for k, v in box.items()}
                    keys = {"game_id": number, "season": season, "date": date, "team_id": t,
                            "opp_id": o, "as_of": date + pd.Timedelta(days=1)}
                    team_rows.append(keys | box | {"pts": float(pts), "opp_pts": float(opp),
                                                   "overtimes": 0, "is_home": t == home})
                    rim.append(keys | {"pbp_fga": 58, "rim_fga": int(rng.integers(12, 28)),
                                       "rim_fgm": 10})
                    for slot in range(8):
                        minutes = 0.0 if rng.random() < 0.15 else float(rng.integers(5, 36))
                        players.append(keys | {k: v / 8 for k, v in box.items()} | {
                            "player_id": t * 100 + slot, "min": minutes, "pts": pts / 8,
                            "played": minutes > 0})
            for t in ids:
                torvik.append({"season": season, "team_id": t, "rated_through": date,
                               "as_of": date + pd.Timedelta(days=1), "record": "1-1",
                               "adjoe": 100 + rng.normal(0, 5), "adjde": 100 + rng.normal(0, 5),
                               "adjt": 68 + rng.normal()})
    seasons = pd.DataFrame([{"season": s, "team_id": t, "conference": "A" if t % 2 else "B"}
                            for s in (2015, 2016) for t in ids])
    rosters = pd.DataFrame([{"season": s, "team_id": t, "player_id": t * 100 + k}
                            for s in (2015, 2016) for t in ids for k in range(8)])
    recruiting = pd.DataFrame([{"season": 2016, "team_id": t, "recruit_rating": 10.0 * t}
                               for t in ids])
    return {"games": pd.DataFrame(games), "team_games": pd.DataFrame(team_rows),
            "player_games": pd.DataFrame(players), "rim": pd.DataFrame(rim),
            "torvik": pd.DataFrame(torvik), "team_seasons": seasons, "rosters": rosters,
            "recruiting": recruiting}


def scramble_from(tables, day, rng):
    """Replace every result, box score and rating produced on or after `day` with nonsense."""
    out = {k: v.copy() for k, v in tables.items()}
    for name in ("games", "team_games", "player_games", "rim"):
        later = out[name]["date"] >= day
        numbers = {"games": ["home_score", "away_score"],
                   "team_games": [*BOX, "pts", "opp_pts"],
                   "player_games": [*BOX, "pts", "min"],
                   "rim": ["pbp_fga", "rim_fga", "rim_fgm"]}[name]
        for column in numbers:
            values = rng.integers(1, 200, int(later.sum()))
            out[name][column] = out[name][column].astype("float64")
            out[name].loc[later, column] = values
    later = out["torvik"]["rated_through"] >= day
    out["torvik"].loc[later, ["adjoe", "adjde", "adjt"]] = 500.0
    return out


def erase_from(tables, day):
    """What the pipeline would really have had that morning: no results from `day` onward."""
    out = {k: v.copy() for k, v in tables.items()}
    for name in ("team_games", "player_games", "rim"):
        out[name] = out[name][out[name]["date"] < day]
    out["torvik"] = out["torvik"][out["torvik"]["rated_through"] < day]
    later = out["games"]["date"] >= day
    out["games"].loc[later, "status"] = "scheduled"
    for column in ("home_score", "away_score"):
        out["games"][column] = out["games"][column].astype("float64")
        out["games"].loc[later, column] = np.nan
    return out


def features_on(tables, seasons, day):
    features, _ = build_features(tables, seasons, [day], workers=1)
    return features.drop(columns=["status", "home_score", "away_score"])


def assert_same(a, b):
    assert len(a) > 0
    pd.testing.assert_frame_equal(a, b, check_dtype=False, rtol=1e-9, atol=1e-9)


@pytest.mark.parametrize("round_number", [0, 1, 9])
def test_changing_the_future_changes_nothing(round_number):
    tables = league()
    day = sorted(tables["games"].query("season == 2016")["date"].unique())[round_number]
    before = features_on(tables, [2015, 2016], day)
    scrambled = scramble_from(tables, day, np.random.default_rng(1))
    assert_same(before, features_on(scrambled, [2015, 2016], day))
    assert_same(before, features_on(erase_from(tables, day), [2015, 2016], day))


def test_changing_the_past_does_change_features():
    """Guards against the test above passing because features ignore results altogether."""
    tables = league()
    days = sorted(tables["games"].query("season == 2016")["date"].unique())
    before = features_on(tables, [2015, 2016], days[9])
    after = features_on(scramble_from(tables, days[8], np.random.default_rng(1)),
                        [2015, 2016], days[9])
    moved = [c for c in before.select_dtypes("number") if c not in FACTS
             and not np.allclose(before[c], after[c])]
    expected = {"base_margin", "base_total", "elo_diff", "form_diff", "luck_diff", "efg_diff",
                "rim_diff", "missing_diff", "home_extra", "torvik_margin"}
    assert expected <= set(moved)


def test_betting_lines_never_reach_the_features():
    tables = league()
    day = tables["games"]["date"].max()
    plain = features_on(tables, [2015, 2016], day)
    lines = tables["games"][["game_id"]].assign(spread=-99.0, total=1.0)
    assert_same(plain, features_on(tables | {"lines": lines}, [2015, 2016], day))
    assert not [c for c in plain if "spread" in c or "moneyline" in c or "line" in c]


def test_same_day_games_do_not_see_each_other():
    tables = league()
    games = tables["games"]
    elo = context.elo_ratings(games).merge(games[["game_id", "date"]], on="game_id")
    first = elo[elo["date"] == games["date"].min()]
    assert set(first["elo_diff"].abs()) <= {0.0, context.ELO["home"]}


@pytest.mark.skipif(not (config.TABLES / "rosters.parquet").exists(),
                    reason="run `python -m pipeline build` first")
@pytest.mark.parametrize("day", ["2015-11-13", "2016-01-16"])
def test_real_data_has_no_leaks(day):
    names = ["games", "team_games", "player_games", "rim", "torvik", "team_seasons", "rosters",
             "recruiting"]
    keep = [("season", "in", [2015, 2016])]
    tables = {n: pd.read_parquet(config.TABLES / f"{n}.parquet", filters=keep) for n in names}
    day = pd.Timestamp(day)
    before = features_on(tables, [2015, 2016], day)
    assert_same(before, features_on(erase_from(tables, day), [2015, 2016], day))


@pytest.mark.parametrize("missing", ["rosters", "recruiting", "torvik", "rim"])
def test_features_survive_a_missing_source(missing):
    tables = league()
    day = tables["games"]["date"].max()
    # A third season makes sure the learned preseason blend is used.
    for name, table in list(tables.items()):
        extra = table[table["season"] == 2016].copy()
        extra["season"] = 2017
        for column in ("date", "as_of", "rated_through", "tip_utc"):
            if column in extra:
                extra[column] += pd.Timedelta(days=365)
        if "game_id" in extra:
            extra["game_id"] += 10_000
        tables[name] = pd.concat([table, extra], ignore_index=True)
    del tables[missing]
    day = tables["games"]["date"].max()
    f = features_on(tables, [2015, 2016, 2017], day)
    assert f["base_margin"].notna().all()
    if missing != "torvik":
        assert f.notna().all().all()
