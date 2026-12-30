"""Preseason expectations: last year's rating, returning minutes, transfers and recruiting.

The blend is learned from earlier seasons only. For season S it is fitted on seasons before S.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pipeline.features.ratings import STATS

NEW_TEAM = {"eff_o": -5.0, "eff_d": 5.0}  # a team with no Division I season last year
INPUTS = ["last_o", "last_d", "conference_net", "returning", "incoming", "skill", "background",
          "recruit_rating", "new"]


def player_seasons(player_games: pd.DataFrame) -> pd.DataFrame:
    """Each player's share of a team's minutes and box-score production for every season."""
    stats = ["min", "pts", "fgm", "fga", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk",
             "pf", "tov"]
    p = player_games.loc[player_games["played"], ["season", "team_id", "player_id", *stats]]
    p = p.astype(dict.fromkeys(stats, "float64") | {"player_id": "int64"})
    out = p.groupby(["season", "team_id", "player_id"], as_index=False)[stats].sum()
    team = out.groupby(["season", "team_id"])["min"].transform("sum")
    out["share"] = 5 * out["min"] / team  # 1.0 means on court for every minute
    # Hollinger's game score, per 40 minutes, steadied for players who barely played.
    out["score"] = (out["pts"] + 0.4 * out["fgm"] - 0.7 * out["fga"]
                    - 0.4 * (out["fta"] - out["ftm"]) + 0.7 * out["oreb"] + 0.3 * out["dreb"]
                    + out["stl"] + 0.7 * out["ast"] + 0.7 * out["blk"] - 0.4 * out["pf"]
                    - out["tov"])
    totals = out.groupby("season")[["score", "min"]].transform("sum")
    average = totals["score"] / totals["min"]
    out["skill"] = 40 * (out["score"] - average * out["min"]) / (out["min"] + 200)
    return out[["season", "team_id", "player_id", "share", "skill"]]


def preseason_inputs(
    season: int,
    teams: pd.DataFrame,
    final: pd.DataFrame | None,
    players: pd.DataFrame,
    rosters: pd.DataFrame,
    recruiting: pd.DataFrame,
) -> pd.DataFrame:
    """One row per team. `final` is last season's closing ratings, indexed by team."""
    now = teams[teams["season"] == season].set_index("team_id")
    out = pd.DataFrame(index=now.index)
    last = final.reindex(now.index) if final is not None else pd.DataFrame(index=now.index)
    out["new"] = (last["eff_o"].isna() if "eff_o" in last else True) * 1.0
    out["last_o"] = last.get("eff_o", pd.Series(np.nan, now.index)).fillna(NEW_TEAM["eff_o"])
    out["last_d"] = last.get("eff_d", pd.Series(np.nan, now.index)).fillna(NEW_TEAM["eff_d"])
    net = out["last_o"] - out["last_d"]
    out["conference_net"] = net.groupby(now["conference"]).transform("mean")

    before = players[players["season"] == season - 1].sort_values("share")
    before = before.drop_duplicates("player_id", keep="last").rename(
        columns={"team_id": "old_team"})
    roster = rosters[rosters["season"] == season][["team_id", "player_id"]].drop_duplicates()
    joined = roster.merge(before, on="player_id")
    if final is not None:
        old_net = joined["old_team"].map(final["eff_o"] - final["eff_d"]).fillna(-10.0)
    else:
        old_net = 0.0
    joined["w_skill"] = joined["share"] * joined["skill"]
    joined["w_net"] = joined["share"] * old_net / 5
    same = joined["old_team"] == joined["team_id"]
    out["returning"] = joined[same].groupby("team_id")["share"].sum()
    out["incoming"] = joined[~same].groupby("team_id")["share"].sum()
    out["skill"] = joined.groupby("team_id")["w_skill"].sum()
    out["background"] = joined.groupby("team_id")["w_net"].sum()
    out["recruit_rating"] = recruiting[recruiting["season"] == season].drop_duplicates(
        "team_id").set_index("team_id")["recruit_rating"]
    has_roster = out.index.isin(roster["team_id"])
    out.loc[has_roster] = out.loc[has_roster].fillna(0.0)
    out["recruit_rating"] = out["recruit_rating"].fillna(0.0)
    return out


def preseason_ratings(
    inputs: pd.DataFrame, final: pd.DataFrame | None, history: list[pd.DataFrame],
) -> pd.DataFrame:
    """Prior deviations for every statistic. `history` holds earlier seasons' inputs + outcome."""
    prior = pd.DataFrame(index=inputs.index)
    for stat, (_, keep) in STATS.items():
        for side in ("o", "d"):
            column = f"{stat}_{side}"
            prior[column] = 0.0 if final is None else keep * final[column].reindex(inputs.index)
    for column, value in NEW_TEAM.items():
        prior.loc[inputs["new"] == 1, column] = value if final is not None else 0.0
    if history:
        past = pd.concat(history)
        middle = past[INPUTS].median().fillna(0.0)  # a source may be missing throughout
        for column in ("eff_o", "eff_d"):
            model = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
            model.fit(past[INPUTS].fillna(middle), past[f"actual_{column}"])
            prior[column] = model.predict(inputs[INPUTS].fillna(middle))
            prior[column] -= prior[column].mean()
    return prior.fillna(0.0)
