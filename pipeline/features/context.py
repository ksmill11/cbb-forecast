"""Schedule, travel, home court, shooting luck, absences and Elo. All use earlier games only."""

from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import config

ELO = {"k": 24.0, "home": 85.0, "keep": 0.65, "start": 1500.0}


def both_sides(games: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Two rows per game, one from each team's side."""
    parts = []
    for side, other in (("home", "away"), ("away", "home")):
        part = games[["game_id", "season", "date", *columns]].copy()
        part["side"] = side
        part["team_id"], part["opp_id"] = games[f"{side}_id"], games[f"{other}_id"]
        parts.append(part)
    return pd.concat(parts, ignore_index=True).sort_values(["date", "game_id"])


def elo_ratings(games: pd.DataFrame) -> pd.DataFrame:
    """Pre-game Elo for both teams, updated once a day so same-day games never see each other."""
    k, edge, keep, start = ELO["k"], ELO["home"], ELO["keep"], ELO["start"]
    rating: dict[int, float] = {}
    season, out = None, []
    d1 = games[games["home_d1"] & games["away_d1"]].sort_values(["date", "game_id"])
    for (year, _), day in d1.groupby(["season", "date"], sort=True):
        if year != season:
            rating = {t: start + keep * (r - start) for t, r in rating.items()}
            season = year
        home = np.array([rating.get(t, start) for t in day["home_id"]])
        away = np.array([rating.get(t, start) for t in day["away_id"]])
        gap = home - away + edge * ~day["neutral"].to_numpy()
        expected = 1 / (1 + 10 ** (-gap / 400))
        out.append(pd.DataFrame({"game_id": day["game_id"].to_numpy(), "elo_diff": gap,
                                 "elo_prob": expected}))
        final = (day["status"] == "final").to_numpy()
        margin = (day["home_score"] - day["away_score"]).astype("float64").to_numpy()
        won = np.where(margin > 0, 1.0, 0.0)
        ahead = np.where(margin > 0, gap, -gap)
        # Bigger wins count for more, less so when the favourite was expected to win big.
        scale = np.log1p(np.abs(margin)) * 2.2 / (ahead * 0.001 + 2.2)
        change = np.where(final, k * scale * (won - expected), 0.0)
        for h, a, c in zip(day["home_id"], day["away_id"], change, strict=True):
            rating[h] = rating.get(h, start) + c
            rating[a] = rating.get(a, start) - c
    return pd.concat(out, ignore_index=True)


def _miles(lat1, lon1, lat2, lon2):
    a, b, c, d = map(np.radians, (lat1, lon1, lat2, lon2))
    h = np.sin((c - a) / 2) ** 2 + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2
    return 3958.8 * 2 * np.arcsin(np.sqrt(h))


def travel_and_rest(games: pd.DataFrame, places: pd.DataFrame, homes: pd.DataFrame
                    ) -> pd.DataFrame:
    """Days off, recent workload, distance from home, time zones crossed and altitude gained.

    Only dates and places are used, never results, so upcoming games are fine to include.
    """
    active = games[~games["status"].isin(["postponed", "canceled", "unreported"])]
    t = both_sides(active, ["venue_city", "venue_state"])
    t = t.sort_values(["team_id", "date", "game_id"]).reset_index(drop=True)
    by = t.groupby(["season", "team_id"])["date"]
    t["rest"] = by.diff().dt.days.clip(upper=8).fillna(8.0)
    recent = np.zeros(len(t))
    for back in range(1, 5):
        gap = (t["date"] - by.shift(back)).dt.days
        recent += (gap <= 7).to_numpy()
    t["week"] = recent

    where = places.set_index(["city", "state"])
    offset = {z: pd.Timestamp("2026-01-15", tz=z).utcoffset().total_seconds() / 3600
              for z in where["timezone"].unique()}
    where = where.assign(hours=where["timezone"].map(offset))[
        ["latitude", "longitude", "hours", "elevation_m"]]
    venue = where.reindex(pd.MultiIndex.from_frame(t[["venue_city", "venue_state"]]))
    home = homes.set_index("team_id").reindex(t["team_id"])
    home = where.reindex(pd.MultiIndex.from_frame(home[["city", "state"]]))
    v, h = venue.to_numpy(float), home.to_numpy(float)
    # Unknown places (mostly overseas events) count as no travel difference.
    t["miles"] = np.nan_to_num(_miles(h[:, 0], h[:, 1], v[:, 0], v[:, 1]))
    t["zones"] = np.nan_to_num(np.abs(v[:, 2] - h[:, 2]))
    t["climb"] = np.nan_to_num(np.clip(v[:, 3] - h[:, 3], 0, None)) / 1000
    return t[["game_id", "team_id", "rest", "week", "miles", "zones", "climb"]]


def running_before(values: pd.DataFrame, by: list[str], columns: list[str]) -> pd.DataFrame:
    """Sum and count of `columns` over each group's earlier dates (same-day games excluded)."""
    daily = values.groupby([*by, "date"])[columns].sum()
    daily["count"] = values.groupby([*by, "date"]).size()
    total = daily.groupby(level=by).cumsum() - daily
    return total.reset_index()


def shooting_luck(stats: pd.DataFrame) -> pd.DataFrame:
    """Points per game gained from three-point and free-throw percentages that will not last.

    Measured against that season's average so far, for shots taken and shots allowed. A positive
    value means a team's results so far flatter it.
    """
    s = stats.sort_values("date")
    daily = s.groupby(["season", "date"])[["fg3m", "fg3a", "ftm", "fta"]].sum()
    so_far = daily.groupby(level="season").cumsum() - daily
    so_far = so_far + [0.34 * 500, 500, 0.71 * 500, 500]  # steady at the start of a season
    rate = pd.DataFrame({"three": so_far["fg3m"] / so_far["fg3a"],
                         "free": so_far["ftm"] / so_far["fta"]}).reset_index()
    s = s.merge(rate, on=["season", "date"])
    s["gain"] = 3 * (s["fg3m"] - s["three"] * s["fg3a"]) + s["ftm"] - s["free"] * s["fta"]
    allowed = s[["game_id", "opp_id", "gain"]].rename(
        columns={"opp_id": "team_id", "gain": "allowed"})
    s = s.merge(allowed, on=["game_id", "team_id"])
    s["luck"] = s["gain"] - s["allowed"]
    out = s[["season", "team_id", "date", "luck"]].copy()
    out["games"] = 1.0
    return out


def absences(player_games: pd.DataFrame, skill: pd.DataFrame, window: int = 10) -> pd.DataFrame:
    """After each game: how much of a team's usual rotation did not play in it.

    A player's usual role is their average minutes over the team's last ten games, counting zero
    for games missed, so long-term absences fade out as the ratings adjust to them.
    """
    p = player_games[["season", "team_id", "date", "game_id", "player_id", "min"]].copy()
    p["min"] = p["min"].astype("float64").fillna(0.0)
    # Skill is last season's, at any school, so nothing later than the game is used.
    best = skill.sort_values("share").drop_duplicates(["season", "player_id"], keep="last")
    skills = {(r.season + 1, r.player_id): r.skill for r in best.itertuples()}
    rows = []
    for (season, team), group in p.groupby(["season", "team_id"], sort=False):
        table = group.pivot_table(index=["date", "game_id"], columns="player_id", values="min",
                                  aggfunc="sum", fill_value=0.0).sort_index()
        minutes = table.to_numpy()
        if len(minutes) < 2:
            continue
        usual = table.rolling(window, min_periods=1).mean().to_numpy()
        out_now = (minutes == 0) & (usual >= 4)
        level = np.array([skills.get((season, q), 0.0) for q in table.columns])
        rows.append(pd.DataFrame({
            "season": season, "team_id": team,
            "date": table.index.get_level_values("date"),
            "missing": (usual * out_now).sum(axis=1) / 200,
            "missing_skill": (usual * out_now * level).sum(axis=1) / 40,
        }))
    if not rows:  # opening day: nobody has missed anything yet
        return pd.DataFrame({
            "season": pd.Series(dtype="int64"), "team_id": pd.Series(dtype="int64"),
            "date": pd.Series(dtype="datetime64[ns]"), "missing": pd.Series(dtype="float64"),
            "missing_skill": pd.Series(dtype="float64")})
    return pd.concat(rows, ignore_index=True)


def latest_before(left: pd.DataFrame, right: pd.DataFrame, columns: list[str],
                  by: list[str]) -> pd.DataFrame:
    """For each row in `left`, the last `right` row with a strictly earlier date."""
    order = left.reset_index().sort_values("date")
    found = pd.merge_asof(order, right.sort_values("date")[[*by, "date", *columns]], on="date",
                          by=by, allow_exact_matches=False)
    return found.set_index("index").loc[left.index, columns]


def read_places() -> tuple[pd.DataFrame, pd.DataFrame]:
    return (pd.read_csv(config.REFERENCE / "places.csv"),
            pd.read_csv(config.REFERENCE / "home_cities.csv"))


def apply_overrides(f: pd.DataFrame, player_games: pd.DataFrame, overrides: pd.DataFrame
                    ) -> pd.DataFrame:
    """Adjust the absence features for players listed in manual/overrides.csv.

    `out` and `doubtful` add the player's usual minutes to the team's missing minutes, unless they
    already missed the last game. `available` takes them back out if they did.
    """
    if overrides.empty:
        return f
    f = f.copy()
    ids = pd.read_csv(config.REFERENCE / "teams.csv").set_index("name")["team_id"]
    for row in overrides.itertuples():
        if row.team not in ids:
            raise ValueError(f"overrides.csv: unknown team {row.team!r}; "
                             "use the name in reference/teams.csv")
        team = ids[row.team]
        hit = (f["date"] == row.game_date) & ((f["home_id"] == team) | (f["away_id"] == team))
        if not hit.any() or row.status == "questionable":
            continue
        p = player_games[(player_games["team_id"] == team)
                         & (player_games["season"] == f.loc[hit, "season"].iloc[0])
                         & (player_games["date"] < row.game_date)]
        dates = p[["date", "game_id"]].drop_duplicates().sort_values("date").tail(10)
        mine = p[p["player"].str.casefold() == row.player.casefold()]
        if mine.empty:
            raise ValueError(f"overrides.csv: {row.player!r} has not appeared for {row.team}")
        minutes = dates.merge(mine[["game_id", "min"]], on="game_id", how="left")["min"].fillna(0)
        sat_out, usual = minutes.iloc[-1] == 0, float(minutes.mean()) / 200
        change = 0.0
        if row.status in ("out", "doubtful") and not sat_out:
            change = usual
        elif row.status == "available" and sat_out:
            change = -usual if usual * 200 >= 4 else 0.0
        sign = np.where(f.loc[hit, "home_id"] == team, 1, -1)
        f.loc[hit, "missing_diff"] += sign * change
        f.loc[hit, "missing_sum"] += change
    return f
