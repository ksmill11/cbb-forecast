"""Player stat lines: nothing from the future, 200 minutes a team, and an honest log."""

import json

import numpy as np
import pandas as pd
import pytest

from pipeline import config
from pipeline.export import live_players
from pipeline.features.players import build_player_rows
from pipeline.models.players import SHOWN, PlayerModel, add_context

DAYS = pd.date_range("2025-11-05", periods=16, freq="3D")
COUNTS = ["fga", "fta", "fg3m", "oreb", "dreb", "ast", "stl", "blk", "tov", "pts"]


def league(seed=0):
    """Six invented teams of nine players, playing every third day for two seasons."""
    rng = np.random.default_rng(seed)
    games, lines = [], []
    for year in (2025, 2026):
        for k, day in enumerate(DAYS - pd.DateOffset(years=2026 - year)):
            order = np.roll(np.arange(1, 7), k)
            for j in range(3):
                game = year * 1000 + k * 10 + j
                home, away = int(order[j]), int(order[5 - j])
                games.append({"game_id": game, "season": year, "date": day, "status": "final",
                              "home_id": home, "away_id": away,
                              "tip_utc": day.tz_localize("UTC") + pd.Timedelta(hours=24)})
                for team, other in ((home, away), (away, home)):
                    out = rng.integers(0, 9) if rng.random() < 0.4 else -1
                    share = np.array([32, 31, 30, 28, 25, 20, 16, 11, 7.0]) + rng.normal(0, 3, 9)
                    share[out if out >= 0 else 8] *= out < 0
                    share = np.maximum(share, 0) * 200 / np.maximum(share, 0).sum()
                    for i, m in enumerate(share):
                        stats = {c: float(rng.poisson(m * r)) for c, r in zip(
                            COUNTS, [.3, .1, .04, .04, .1, .07, .03, .02, .06, .36], strict=True)}
                        lines.append({"game_id": game, "season": year, "date": day,
                                      "team_id": team, "opp_id": other, "min": m,
                                      "player_id": float(team * 100 + i), "starter": i < 5,
                                      "player": f"P{team}{i}", **stats})
    p = pd.DataFrame(lines)
    t = p.groupby(["game_id", "season", "date", "team_id", "opp_id"], as_index=False)[COUNTS].sum()
    return {"games": pd.DataFrame(games), "player_games": p, "team_games": t}


def features(games):
    return games.assign(base_margin=2.0, base_total=140.0, pace=68.0)


@pytest.fixture(scope="module")
def tables():
    return league()


@pytest.fixture(scope="module")
def rows(tables):
    r = build_player_rows(tables, [2026])
    return add_context(r, features(tables["games"]))


@pytest.fixture(scope="module")
def model(rows):
    m = PlayerModel().fit(rows)
    return m.calibrate(m.predict(rows), rows)


def known(rows, day):
    r = rows[rows["date"] == day].drop(columns=[c for c in rows if c.startswith("actual_")])
    return r.sort_values(["game_id", "team_id", "player_id"]).reset_index(drop=True)


@pytest.mark.parametrize("day", [DAYS[4], DAYS[11]])
def test_changing_any_game_from_a_date_on_changes_nothing_known_before_it(tables, rows, day):
    changed = {k: v.copy() for k, v in tables.items()}
    for name in ("player_games", "team_games"):
        t = changed[name]
        later = t["date"] >= day
        t.loc[later, COUNTS] = t.loc[later, COUNTS] * 3 + 5
        if "min" in t:
            t.loc[later, "min"] = t.loc[later, "min"].to_numpy()[::-1]
    again = add_context(build_player_rows(changed, [2026]), features(tables["games"]))
    pd.testing.assert_frame_equal(known(rows, day), known(again, day))


def test_an_unplayed_date_gives_the_same_rows_as_the_backtest(tables, rows):
    day = DAYS[9]
    today = {"games": tables["games"].copy()}
    today["games"].loc[today["games"]["date"] >= day, "status"] = "scheduled"
    for name in ("player_games", "team_games"):
        today[name] = tables[name][tables[name]["date"] < day]
    live = add_context(build_player_rows(today, [2026], [day]), features(tables["games"]))
    pd.testing.assert_frame_equal(known(rows, day), known(live, day))


@pytest.mark.skipif(not (config.TABLES / "player_games.parquet").exists(),
                    reason="run `python -m pipeline build` first")
def test_no_leak_with_real_games():
    day = pd.Timestamp("2025-01-15")
    real = {n: pd.read_parquet(config.TABLES / f"{n}.parquet")
            for n in ("games", "player_games", "team_games")}
    real = {n: t[t["season"].isin([2024, 2025])] for n, t in real.items()}
    full = build_player_rows(real, [2025], [day])
    cut = {n: t[t["date"] < day] for n, t in real.items() if n != "games"}
    cut["games"] = real["games"].copy()
    cut["games"].loc[cut["games"]["date"] >= day, "status"] = "scheduled"
    assert len(full) > 500
    pd.testing.assert_frame_equal(known(full, day), known(build_player_rows(cut, [2025], [day]),
                                                          day))


def test_each_team_adds_up_to_200_minutes(rows, model):
    late = rows[rows["team_n"] >= 5]
    p = model.expected_minutes(late)
    total = (p["play"] * p["min"]).groupby([late["game_id"], late["team_id"]]).sum()
    assert np.allclose(total, 200, atol=2) and p["min"].max() <= 38.5


def test_an_absent_player_leaves_minutes_to_teammates(rows, model):
    game = rows[(rows["date"] == DAYS[12]) & (rows["team_id"] == 1)].reset_index(drop=True)
    star = game["ew_min"].idxmax()
    base, out = game.assign(force=1.0), game.assign(force=1.0)
    out.loc[star, "force"] = 0.0
    a, b = model.predict(base), model.predict(out)
    assert b.loc[star, "play"] == 0
    assert (b["min"].drop(star) > a["min"].drop(star)).all()


def test_ranges_hold_about_the_right_share(rows, model):
    q = model.ranges(model.predict(rows))
    on = rows["actual_min"] > 0
    for s in ("pts", "reb"):
        inside = rows[f"actual_{s}"][on].between(q[f"{s}_low"][on], q[f"{s}_high"][on]).mean()
        assert 0.78 < inside < 0.93
    assert all((q[f"{s}_low"] <= q[f"{s}_mid"]).all() for s in SHOWN)


def test_saving_and_loading_changes_nothing(tmp_path, rows, model):
    model.save(tmp_path)
    pd.testing.assert_frame_equal(model.predict(rows), PlayerModel.load(tmp_path).predict(rows))


def test_log_counts_only_lines_made_before_tip_off(tmp_path, tables, model):
    day = DAYS[9]
    games = tables["games"]
    game = games[games["date"] == day].iloc[0]
    none = pd.DataFrame()
    early = (game["tip_utc"] - pd.Timedelta(hours=8)).isoformat()
    late = (game["tip_utc"] + pd.Timedelta(minutes=5)).isoformat()
    logged = [{"game_id": int(game["game_id"]), "logged_at": early, "date": f"{day:%Y-%m-%d}"}]
    lines = live_players.predict(tables, features(games), logged, model, none)
    live_players.write_log(lines, tmp_path)
    wrong = json.loads(json.dumps(lines))
    wrong[0]["logged_at"] = late
    for team in wrong[0]["teams"].values():
        team[0][2] = 99.0
    live_players.write_log(wrong, tmp_path)
    log = live_players.read_log(games, tmp_path)
    assert log["min"].max() < 40 and len(log) >= 14
    d = live_players.graded(log, tables["player_games"], games)
    real = tables["player_games"].query("game_id == @game.game_id").set_index("player_id")["pts"]
    played = d[d["pts_real"].notna()]
    assert (played["pts_real"].to_numpy() == played["player_id"].map(real).to_numpy()).all()
    past = tables["player_games"].query("season == 2026 and date < @day and min > 0")
    average = past.groupby("player_id")["pts"].mean()
    assert np.allclose(played["pts_avg"], played["player_id"].map(average))


def test_ranges_are_narrower_for_their_size_when_the_projection_is_big(model):
    p = pd.DataFrame({s: [4.0, 20.0] for s in ["min", *model.stats]})
    noise = dict.fromkeys(model.stats, [-1.8, 1.3])
    model = PlayerModel(noise={"min": model.noise["min"], **noise})
    q = model.ranges(p)
    width = (q["pts_high"] - q["pts_low"]) / p["pts"]
    assert width[1] < width[0] and q["pts_low"][1] > 5
