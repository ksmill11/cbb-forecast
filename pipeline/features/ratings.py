"""My own opponent-adjusted team ratings, calculated for every date from earlier games only.

For each statistic, every team-game is modelled as

    value = league average + team's offense + opponent's defense + home effect

and solved by ridge regression. Each team starts at a preseason prior and moves away from it as
games are played. Older games count for less. For date D only games before D are included, so a
rating row with `as_of` D may be used for games on D.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve

# Statistic -> (how many games of evidence the prior is worth, share of last year kept).
# Percentages that are mostly luck get strong priors.
STATS: dict[str, tuple[float, float]] = {
    "eff": (5.0, 0.6),
    "pace": (4.0, 0.6),
    "efg": (8.0, 0.5),
    "tov": (6.0, 0.5),
    "orb": (6.0, 0.5),
    "ftr": (8.0, 0.5),
    "fg3r": (4.0, 0.6),
    "fg3p": (25.0, 0.3),
    "fg2p": (12.0, 0.4),
    "ftp": (12.0, 0.4),
    "rim": (6.0, 0.5),
    "rimp": (20.0, 0.3),
}
HALF_LIFE_DAYS = 90.0


@dataclass
class SeasonRatings:
    """`table`: one row per as_of date and team. `league`: average and home effect per date."""

    table: pd.DataFrame
    league: pd.DataFrame


def possessions(t: pd.DataFrame) -> pd.Series:
    return t["fga"] - t["oreb"] + t["tov"] + 0.475 * t["fta"]


def game_stats(team_games: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Tempo-free statistics for each side of each Division I game that has a box score."""
    keep = games.loc[games["home_d1"] & games["away_d1"], ["game_id", "neutral"]]
    numbers = [c for c in team_games.columns if str(team_games[c].dtype) in ("Float64", "Int64")]
    own = team_games.astype(dict.fromkeys(numbers, "float64")).merge(keep, on="game_id")
    own["poss"] = possessions(own)
    other = own[["game_id", "team_id", "poss", "dreb"]].rename(
        columns={"team_id": "opp_id", "poss": "opp_poss", "dreb": "opp_dreb"})
    t = own.merge(other, on=["game_id", "opp_id"])
    t = t[(t["poss"] > 30) & (t["opp_poss"] > 30)].copy()
    shared = (t["poss"] + t["opp_poss"]) / 2
    out = t[["game_id", "season", "date", "team_id", "opp_id", "pts", "opp_pts", "fg3m", "fg3a",
             "ftm", "fta"]].copy()
    out["home"] = np.where(t["neutral"], 0.0, np.where(t["is_home"], 0.5, -0.5))
    out["poss"] = shared
    out["eff"] = 100 * t["pts"] / shared
    out["pace"] = shared * 40 / (40 + 5 * t["overtimes"])
    out["efg"] = 100 * (t["fgm"] + 0.5 * t["fg3m"]) / t["fga"]
    out["tov"] = 100 * t["tov"] / shared
    out["orb"] = 100 * t["oreb"] / (t["oreb"] + t["opp_dreb"]).clip(lower=1)
    out["ftr"] = 100 * t["fta"] / t["fga"]
    out["fg3r"] = 100 * t["fg3a"] / t["fga"]
    out["fg3p"] = 100 * t["fg3m"] / t["fg3a"].clip(lower=1)
    out["fg2p"] = 100 * (t["fgm"] - t["fg3m"]) / (t["fga"] - t["fg3a"]).clip(lower=1)
    out["ftp"] = 100 * t["ftm"] / t["fta"].clip(lower=1)
    return out.sort_values(["date", "game_id", "team_id"]).reset_index(drop=True)


def rate_season(
    stats: pd.DataFrame,
    dates: list[pd.Timestamp],
    teams: list[int],
    prior: pd.DataFrame,
    league_prior: pd.DataFrame,
    half_life: float = HALF_LIFE_DAYS,
    settings: dict[str, tuple[float, float]] | None = None,
) -> SeasonRatings:
    """Rate every team as of each date.

    `prior` is indexed by team with columns `<stat>_o` and `<stat>_d` (deviations from average).
    `league_prior` is indexed by stat with columns `mean` and `home`.
    """
    settings = settings or STATS
    names = list(settings)
    n = len(teams)
    index = {team: i for i, team in enumerate(teams)}
    size = 2 * n + 2  # offenses, defenses, league average, home effect
    start = np.zeros((size, len(names)))
    prior = prior.reindex(teams).fillna(0.0)
    for j, stat in enumerate(names):
        start[:n, j] = prior[f"{stat}_o"]
        start[n:2 * n, j] = prior[f"{stat}_d"]
        start[-2, j], start[-1, j] = league_prior.loc[stat, ["mean", "home"]]

    known = stats[stats["team_id"].isin(index) & stats["opp_id"].isin(index)]
    by_day = dict(iter(known.groupby("date")))
    pending = sorted(by_day)
    gram, moment = np.zeros((size, size)), np.zeros((size, len(names)))
    played = np.zeros(n)
    clock: pd.Timestamp | None = None
    groups: dict[float, list[int]] = {}
    for j, stat in enumerate(names):
        groups.setdefault(settings[stat][0], []).append(j)

    tables, leagues = [], []
    solved, dirty = start.copy(), False
    for as_of in sorted(dates):
        while pending and pending[0] < as_of:  # strictly earlier games only
            day = pending.pop(0)
            if clock is not None:
                fade = 0.5 ** ((day - clock).days / half_life)
                gram *= fade
                moment *= fade
            clock = day
            rows = by_day[day]
            team = rows["team_id"].map(index).to_numpy()
            opp = rows["opp_id"].map(index).to_numpy() + n
            design = np.zeros((len(rows), size))
            line = np.arange(len(rows))
            design[line, team] = 1
            design[line, opp] = 1
            design[:, -2] = 1
            design[:, -1] = rows["home"]
            # Work with the distance from the prior, so shrinking means "back to the prior".
            # A missing statistic counts as "no surprise".
            surprise = np.nan_to_num(rows[names].to_numpy() - design @ start)
            gram += design.T @ design
            moment += design.T @ surprise
            np.add.at(played, team, 1)
            dirty = True
        if dirty:
            for strength, columns in groups.items():
                penalty = np.full(size, strength)
                penalty[-2], penalty[-1] = 20.0, 200.0
                factor = cho_factor(gram + np.diag(penalty), check_finite=False)
                solved[:, columns] = start[:, columns] + cho_solve(
                    factor, moment[:, columns], check_finite=False)
            dirty = False
        table = {"as_of": as_of, "team_id": teams, "games": played.copy()}
        for j, stat in enumerate(names):
            table[f"{stat}_o"] = solved[:n, j].copy()
            table[f"{stat}_d"] = solved[n:2 * n, j].copy()
        tables.append(pd.DataFrame(table))
        leagues.append(pd.DataFrame({"as_of": as_of, "stat": names, "mean": solved[-2].copy(),
                                     "home": solved[-1].copy()}))
    return SeasonRatings(pd.concat(tables, ignore_index=True),
                         pd.concat(leagues, ignore_index=True))
