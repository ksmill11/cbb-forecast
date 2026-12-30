"""What we know about every player before each game.

One row per player and game, for everyone who has already played for that team this season. Every
number comes from games on earlier dates. Recent games count more than old ones.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

RATES = ["shots", "pts", "reb", "ast", "fg3m", "stl", "blk", "tov"]  # tracked per minute played
KEEP = 0.93  # weight kept by a game each time a player plays another one
KEEP_FAST = 0.75
KEEP_TEAM = 0.95
CONTEXT = ["game_id", "date", "team_id", "opp_id"]


def tidy(player_games: pd.DataFrame) -> pd.DataFrame:
    p = player_games[player_games["player_id"].notna()].copy()
    number = ["min", "fga", "fta", "fg3m", "oreb", "dreb", "ast", "stl", "blk", "tov", "pts"]
    p[number] = p[number].astype("float64").fillna(0.0)
    p["player_id"] = p["player_id"].astype("int64")
    p["shots"] = p["fga"] + 0.44 * p["fta"]  # scoring chances used
    p["reb"] = p["oreb"] + p["dreb"]
    p["starter"] = p["starter"].astype("float64")
    keys = ["season", "team_id", "game_id", "date", "player_id"]
    return p.groupby(keys, as_index=False)[["min", "starter", *RATES]].sum()


def last_season(p: pd.DataFrame) -> pd.DataFrame:
    """Each player's previous season, at any school, keyed by the season it helps to predict."""
    played = p[p["min"] > 0]
    s = played.groupby(["season", "player_id"])[["min", *RATES]].sum()
    s["n"] = played.groupby(["season", "player_id"]).size()
    s = s.reset_index()
    s["season"] += 1
    return s


def _team(job: tuple) -> dict[str, np.ndarray]:
    """All rows for one team's season. `dates` are its games in order, played and upcoming."""
    dates, done, players, minutes, starts, stats, old = job
    games, count = len(dates), len(players)
    zero = np.zeros(count)
    now = {"n": zero.copy(), "w": zero.copy(), "m": zero.copy(), "fw": zero.copy(),
           "fm": zero.copy(), "start": zero.copy(), "sum_min": zero.copy(),
           "last_min": zero.copy(), "missed": zero.copy(), "recent": zero.copy(),
           "stat": np.zeros((count, len(RATES))), "sum": np.zeros((count, len(RATES))),
           "team_n": 0.0}
    five = [[] for _ in range(count)]
    out: dict[str, list] = {}
    waiting: list[int] = []
    for g in range(games):
        # Learn from earlier dates only. Two games on one date never inform each other.
        while waiting and dates[waiting[0]] < dates[g]:
            k = waiting.pop(0)
            on = minutes[k] > 0
            if not on.any():
                continue
            now["team_n"] += 1
            for key, keep in (("w", KEEP), ("m", KEEP), ("start", KEEP), ("fw", KEEP_FAST),
                              ("fm", KEEP_FAST)):
                now[key][on] *= keep
            now["stat"][on] *= KEEP
            now["w"] += on
            now["m"] += minutes[k]
            now["fw"] += on
            now["fm"] += minutes[k]
            now["start"] += starts[k] * on
            now["stat"] += stats[k]
            now["sum"] += stats[k]
            now["n"] += on
            now["sum_min"] += minutes[k]
            now["last_min"] = np.where(on, minutes[k], now["last_min"])
            now["missed"] = np.where(on, 0, now["missed"] + 1)
            now["recent"] = 0.8 * now["recent"] + 0.2 * on
            for i in np.flatnonzero(on):
                five[i] = [*five[i][-4:], (minutes[k][i], *stats[k][i])]
        if done[g]:
            waiting.append(g)
        seen = np.flatnonzero(now["n"] > 0)
        if not len(seen):
            continue
        n, w = now["n"][seen], now["w"][seen]
        row = {"game": np.full(len(seen), g), "player_id": players[seen], "n": n,
               "team_n": np.full(len(seen), now["team_n"]),
               "avg_min": now["sum_min"][seen] / n, "ew_min": now["m"][seen] / w,
               "fast_min": now["fm"][seen] / now["fw"][seen], "last_min": now["last_min"][seen],
               "start": now["start"][seen] / w, "missed": now["missed"][seen],
               "recent": now["recent"][seen] / (1 - 0.8 ** now["team_n"]),
               "ew_total": now["m"][seen], "actual_min": minutes[g][seen]}
        last5 = np.array([np.mean(five[i], axis=0) for i in seen])
        row["last5_min"] = last5[:, 0]
        for j, stat in enumerate(RATES):
            row[f"ew_{stat}"] = now["stat"][seen, j]
            row[f"avg_{stat}"] = now["sum"][seen, j] / n
            row[f"last5_{stat}"] = last5[:, j + 1]
            row[f"actual_{stat}"] = stats[g][seen, j]
        for key, value in old.items():
            row[f"old_{key}"] = value[seen]
        for key, value in row.items():
            out.setdefault(key, []).append(value)
    return {k: np.concatenate(v) for k, v in out.items()}


def _season(job: tuple) -> pd.DataFrame:
    season, p, schedule, old = job
    old = old.set_index("player_id")
    frames = []
    lines = dict(list(p.groupby("team_id")))
    for team, s in schedule.groupby("team_id"):
        if team not in lines:
            continue
        s = s.sort_values(["date", "game_id"]).reset_index(drop=True)
        mine = lines[team]
        mine = mine[mine["game_id"].isin(s["game_id"])]
        players = np.sort(mine.loc[mine["min"] > 0, "player_id"].unique())
        if not len(players):
            continue
        mine = mine[mine["player_id"].isin(players)]
        g = s["game_id"].searchsorted(mine["game_id"], sorter=s["game_id"].argsort())
        g = s["game_id"].argsort().to_numpy()[g]
        i = np.searchsorted(players, mine["player_id"])
        minutes, starts = np.zeros((len(s), len(players))), np.zeros((len(s), len(players)))
        stats = np.zeros((len(s), len(players), len(RATES)))
        minutes[g, i], starts[g, i] = mine["min"], mine["starter"]
        stats[g, i] = mine[RATES].to_numpy()
        before = old.reindex(players)[["n", "min", *RATES]].fillna(0.0)
        rows = _team((s["date"].to_numpy(), s["done"].to_numpy(), players, minutes, starts, stats,
                      {c: before[c].to_numpy() for c in before}))
        if rows:
            frame = pd.DataFrame(rows)
            frames.append(frame.join(s[CONTEXT], on="game").drop(columns="game"))
    return pd.concat(frames, ignore_index=True).assign(season=season) if frames else pd.DataFrame()


def team_form(team_games: pd.DataFrame, schedule: pd.DataFrame) -> pd.DataFrame:
    """What each team makes and allows, before each game, compared with the league so far."""
    stats = ["pts", "reb", "ast", "fg3m", "stl", "blk", "tov"]
    t = team_games.copy()
    t["reb"] = t["oreb"] + t["dreb"]
    t = t[["game_id", "season", "date", "team_id", "opp_id", *stats]]
    t[stats] = t[stats].astype("float64")
    both = t.merge(t[["game_id", "team_id", *stats]], left_on=["game_id", "opp_id"],
                   right_on=["game_id", "team_id"], suffixes=("", "_against"))
    names = [*stats, *(f"{s}_against" for s in stats)]
    both = both.sort_values(["date", "game_id"])
    league = both.groupby(["season", "date"])[stats].agg(["sum", "count"])
    typical = pd.DataFrame({s: league[s]["sum"].groupby("season").cumsum()
                            / league[s]["count"].groupby("season").cumsum() for s in stats})
    # Ratios to the league average are shrunk towards 1 by six games' worth.
    totals = both.groupby(["season", "team_id", "date"])[names].sum()
    totals["games"] = both.groupby(["season", "team_id", "date"]).size()
    totals = totals.groupby(level=["season", "team_id"]).cumsum().reset_index()
    totals = totals.merge(typical.reset_index(), on=["season", "date"], suffixes=("", "_typical"))
    for name in names:
        usual = totals[f"{name.removesuffix('_against')}_typical"]
        totals[f"rel_{name}"] = ((totals[name] + 6 * usual) / (totals["games"] + 6)) / usual
    keep = [f"rel_{n}" for n in names]
    left = schedule[["season", "team_id", "date"]].drop_duplicates().sort_values("date")
    return pd.merge_asof(left, totals[["season", "team_id", "date", *keep]].sort_values("date"),
                         on="date", by=["season", "team_id"], allow_exact_matches=False)


def build_player_rows(tables: dict[str, pd.DataFrame], seasons: list[int],
                      dates: list[pd.Timestamp] | None = None) -> pd.DataFrame:
    """Rows for every game in `seasons`, or only the games on `dates`."""
    plain = {}
    for name in ("games", "player_games", "team_games"):
        plain[name] = tables[name].assign(
            date=pd.to_datetime(tables[name]["date"]).astype("datetime64[ns]"))
        ids = [c for c in plain[name] if c == "season" or c.endswith("_id") and c != "player_id"
               and c != "venue_id"]
        plain[name] = plain[name].astype(dict.fromkeys(ids, "int64"))
    games = plain["games"]
    games = games[games["season"].isin(seasons)
                  & ~games["status"].isin(["postponed", "canceled", "unreported"])]
    p = plain["player_games"]
    p = tidy(p[p["season"].between(min(seasons) - 1, max(seasons))])
    old = last_season(p)
    p = p[p["game_id"].isin(games.loc[games["status"] == "final", "game_id"])]
    schedule = pd.concat([pd.DataFrame({
        "game_id": games["game_id"], "season": games["season"], "date": games["date"],
        "team_id": games[f"{a}_id"], "opp_id": games[f"{b}_id"],
        "done": games["status"] == "final"}) for a, b in (("home", "away"), ("away", "home"))])
    if dates is not None:
        teams = schedule.loc[schedule["date"].isin(dates), "team_id"]
        schedule = schedule[schedule["team_id"].isin(teams) & (schedule["date"] <= max(dates))]
    jobs = [(s, p[p["season"] == s], schedule[schedule["season"] == s], old[old["season"] == s])
            for s in seasons]
    if len(jobs) > 1:
        with ProcessPoolExecutor(min(os.cpu_count() or 1, len(jobs))) as pool:
            rows = pd.concat(list(pool.map(_season, jobs)), ignore_index=True)
    else:
        rows = _season(jobs[0])
    if rows.empty:
        return rows
    if dates is not None:
        rows = rows[rows["date"].isin(dates)]
    rows["date"] = rows["date"].astype("datetime64[ns]")
    form = team_form(plain["team_games"][plain["team_games"]["season"].isin(seasons)], schedule)
    own = [c for c in form if c.startswith("rel_") and not c.endswith("_against")]
    allowed = [c for c in form if c.endswith("_against")]
    rows = rows.merge(form[["season", "team_id", "date", *own]],
                      on=["season", "team_id", "date"], how="left")
    rows = rows.merge(form[["season", "team_id", "date", *allowed]].rename(
        columns={"team_id": "opp_id"}), on=["season", "opp_id", "date"], how="left")
    rows[[*own, *allowed]] = rows[[*own, *allowed]].fillna(1.0)
    return rows
