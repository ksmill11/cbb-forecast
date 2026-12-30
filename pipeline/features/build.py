"""One row of features per Division I game, using only what was known before tip-off."""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from pipeline.features import context, priors
from pipeline.features.ratings import STATS, SeasonRatings, game_stats, rate_season

ONE_DAY = pd.Timedelta(days=1)
LEAGUE_START = {"eff": (102.0, 7.0), "pace": (66.0, 0.0), "efg": (49.0, 2.0), "tov": (18.0, -1.0),
                "orb": (30.0, 1.0), "ftr": (36.0, 3.0), "fg3r": (34.0, 0.0), "fg3p": (34.0, 1.0),
                "fg2p": (48.0, 2.0), "ftp": (69.0, 0.5), "rim": (35.0, 0.0), "rimp": (58.0, 2.0)}
FORM_HALF_LIFE = 14.0
FORM = {"eff": (6.0, 0.0)}


def add_rim(stats: pd.DataFrame, rim: pd.DataFrame | None) -> pd.DataFrame:
    """Attach rim attempts. Games without play-by-play take that day's running average."""
    if rim is None:
        rim = pd.DataFrame(columns=["game_id", "team_id", "pbp_fga", "rim_fga", "rim_fgm"])
    out = stats.merge(rim[["game_id", "team_id", "pbp_fga", "rim_fga", "rim_fgm"]],
                      on=["game_id", "team_id"], how="left")
    usable = out["pbp_fga"].astype("float64") >= 25
    out["rim"] = (100 * out["rim_fga"] / out["pbp_fga"]).where(usable).astype("float64")
    out["rimp"] = (100 * out["rim_fgm"] / out["rim_fga"].clip(lower=1)).where(usable
                                                                            ).astype("float64")
    return out.drop(columns=["pbp_fga", "rim_fga", "rim_fgm"])


def _plain_dates(table: pd.DataFrame) -> pd.DataFrame:
    """Give every date column the same precision, which joins on dates require."""
    found = {c: "datetime64[ns]" for c in ("date", "as_of") if c in table}
    return table.astype(found) if found else table


def _league_prior(previous: pd.DataFrame | None) -> pd.DataFrame:
    start = pd.DataFrame(LEAGUE_START, index=["mean", "home"]).T
    if previous is not None:
        start.update(previous)
    return start


def season_chain(stats: pd.DataFrame, tables: dict[str, pd.DataFrame], seasons: list[int]
                 ) -> dict[int, tuple[pd.DataFrame, pd.DataFrame]]:
    """Preseason priors for each season, each built from the seasons before it."""
    players = priors.player_seasons(tables["player_games"])
    # If rosters or recruiting could not be fetched, carry on with last year's ratings alone.
    empty_rosters = pd.DataFrame(columns=["season", "team_id", "player_id"], dtype="int64")
    empty_classes = pd.DataFrame(columns=["season", "team_id", "recruit_rating"], dtype="int64")
    out, history = {}, []
    final, league = None, None
    for season in seasons:
        inputs = priors.preseason_inputs(season, tables["team_seasons"], final, players,
                                         tables.get("rosters", empty_rosters),
                                         tables.get("recruiting", empty_classes))
        prior = priors.preseason_ratings(inputs, final, history)
        start = _league_prior(league)
        out[season] = (prior, start)
        if season == seasons[-1]:
            break
        mine = stats[stats["season"] == season]
        end = mine["date"].max() + ONE_DAY
        closing = rate_season(mine, [end], sorted(prior.index), prior, start)
        previous, final = final, closing.table.set_index("team_id")
        league = closing.league.set_index("stat")[["mean", "home"]]
        if previous is not None:
            history.append(inputs.assign(actual_eff_o=final["eff_o"],
                                         actual_eff_d=final["eff_d"]))
    return out


def _rate(job: tuple) -> tuple[SeasonRatings, SeasonRatings]:
    stats, dates, prior, league = job
    teams = sorted(prior.index)
    with threadpool_limits(1):  # seasons already run side by side
        slow = rate_season(stats, dates, teams, prior, league)
        fast = rate_season(stats, dates, teams, prior, league, FORM_HALF_LIFE, FORM)
    return slow, fast


def build_features(tables: dict[str, pd.DataFrame], seasons: list[int],
                   dates: list[pd.Timestamp] | None = None, workers: int | None = None
                   ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (features, ratings).

    `seasons` must start at the first season so priors can be chained. `dates` limits the output
    to games on those dates. Every number for date D comes from games before D.
    """
    tables = {name: _plain_dates(table) for name, table in tables.items()}
    games = tables["games"]
    games = games[games["season"].isin(seasons)]
    wanted = games[games["home_d1"] & games["away_d1"]
                   & ~games["status"].isin(["postponed", "canceled", "unreported"])]
    if dates is not None:
        wanted = wanted[wanted["date"].isin(dates)]
    stats = add_rim(game_stats(tables["team_games"], games), tables.get("rim"))
    chain = season_chain(stats, tables, seasons)

    todo = [s for s in seasons if (wanted["season"] == s).any()]
    jobs = [(stats[stats["season"] == s],
             sorted(wanted.loc[wanted["season"] == s, "date"].unique()), *chain[s])
            for s in todo]
    workers = workers or min(os.cpu_count() or 1, len(jobs))
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(_rate, jobs))
    else:
        results = [_rate(job) for job in jobs]

    slow = pd.concat([r[0].table.assign(season=s) for s, r in zip(todo, results, strict=True)])
    fast = pd.concat([r[1].table for r in results])[["as_of", "team_id", "eff_o", "eff_d"]]
    slow = slow.merge(fast.rename(columns={"eff_o": "form_o", "eff_d": "form_d"}),
                      on=["as_of", "team_id"])
    league = pd.concat([r[0].league.assign(season=s)
                        for s, r in zip(todo, results, strict=True)])
    league = league.pivot(index="as_of", columns="stat", values=["mean", "home"])
    features = _assemble(wanted, slow, league, tables, stats)
    return features, slow.reset_index(drop=True)


def _assemble(wanted: pd.DataFrame, ratings: pd.DataFrame, league: pd.DataFrame,
              tables: dict[str, pd.DataFrame], stats: pd.DataFrame) -> pd.DataFrame:
    f = wanted[["game_id", "season", "date", "tip_utc", "status", "neutral", "postseason",
                "conference_game", "home_id", "away_id", "home_score", "away_score"]].copy()
    f = f.sort_values(["date", "game_id"]).reset_index(drop=True)
    court = (~f["neutral"]).astype(float)

    side = {}
    for name in ("home", "away"):
        side[name] = f[["date", f"{name}_id"]].merge(
            ratings, left_on=["date", f"{name}_id"], right_on=["as_of", "team_id"], how="left")
    h, a = side["home"], side["away"]
    mean = {s: league["mean"][s].reindex(f["date"]).to_numpy() for s in STATS}
    edge = {s: league["home"][s].reindex(f["date"]).to_numpy() / 2 * court for s in STATS}

    # Expected value of every statistic for each side in this matchup.
    x: dict[str, pd.Series] = {}
    for s in STATS:
        x[f"h_{s}"] = mean[s] + h[f"{s}_o"] + a[f"{s}_d"] + edge[s]
        x[f"a_{s}"] = mean[s] + a[f"{s}_o"] + h[f"{s}_d"] - edge[s]
    pace = (x["h_pace"] + x["a_pace"]) / 2
    f["pace"] = pace
    f["base_margin"] = (x["h_eff"] - x["a_eff"]) * pace / 100
    f["base_total"] = (x["h_eff"] + x["a_eff"]) * pace / 100
    f["games_min"] = np.minimum(h["games"], a["games"]).clip(upper=20)
    f["home_court"] = court

    # Four factors
    for s in ("efg", "tov", "orb", "ftr"):
        f[f"{s}_diff"] = x[f"h_{s}"] - x[f"a_{s}"]
        f[f"{s}_sum"] = x[f"h_{s}"] + x[f"a_{s}"]

    # Style matchups: products of one side's habit and the other side's tendency to allow it.
    def clash(first: str, second: str, scale: float) -> pd.Series:
        return (h[first] * a[second] - a[first] * h[second]) / scale

    f["match_three"] = clash("fg3r_o", "fg3r_d", 20)
    f["match_three_skill"] = clash("fg3r_o", "fg3p_d", 10)
    f["match_boards"] = clash("orb_o", "orb_d", 20)
    f["match_turnovers"] = clash("tov_o", "tov_d", 5)
    f["match_rim"] = clash("rim_o", "rim_d", 20)
    f["match_rim_defense"] = clash("rim_o", "rimp_d", 20)
    f["pace_clash"] = (h["pace_o"] - a["pace_o"]).abs()
    f["fg3r_sum"] = x["h_fg3r"] + x["a_fg3r"]
    f["rim_diff"] = x["h_rim"] - x["a_rim"]

    # Recent form: a fast-moving rating compared with the steady one.
    f["form_diff"] = ((h["form_o"] - h["eff_o"]) - (h["form_d"] - h["eff_d"])
                      - (a["form_o"] - a["eff_o"]) + (a["form_d"] - a["eff_d"]))
    f["form_sum"] = (h["form_o"] - h["eff_o"] + h["form_d"] - h["eff_d"]
                     + a["form_o"] - a["eff_o"] + a["form_d"] - a["eff_d"])

    elo = context.elo_ratings(tables["games"][tables["games"]["season"] <= f["season"].max()])
    f = f.merge(elo, on="game_id", how="left")

    # Schedule and travel
    trips = context.travel_and_rest(
        tables["games"][tables["games"]["season"].isin(f["season"].unique())],
        *context.read_places())
    by_side = {n: f[["game_id", f"{n}_id"]].merge(
        trips, left_on=["game_id", f"{n}_id"], right_on=["game_id", "team_id"], how="left")
        for n in ("home", "away")}
    for column in ("rest", "week", "miles", "zones", "climb"):
        f[f"{column}_diff"] = by_side["home"][column] - by_side["away"][column]
    f["miles_diff"] /= 1000
    f["week_sum"] = by_side["home"]["week"] + by_side["away"]["week"]

    # Shooting luck so far this season
    luck = context.running_before(
        _with_rows_for(context.shooting_luck(stats), f), ["season", "team_id"],
        ["luck", "games"])
    luck["value"] = luck["luck"] / (luck["games"] + 5)
    f["luck_diff"] = _pick(f, luck, "value", "home") - _pick(f, luck, "value", "away")

    # Team-specific home court, from earlier home and away results against expectation
    f["home_extra"] = _home_extra(tables["games"], ratings, league, f)

    # Players who sat out their team's last game
    skill = priors.player_seasons(tables["player_games"])
    gone = context.absences(
        tables["player_games"][tables["player_games"]["season"].isin(f["season"].unique())],
        skill)
    for column in ("missing", "missing_skill"):
        values = {}
        for n in ("home", "away"):
            left = f[["season", "date", f"{n}_id"]].rename(columns={f"{n}_id": "team_id"})
            values[n] = context.latest_before(left, gone, [column], ["season", "team_id"]
                                              )[column].fillna(0.0)
        f[f"{column}_diff"] = values["home"] - values["away"]
        f[f"{column}_sum"] = values["home"] + values["away"]

    f = _add_torvik(f, tables.get("torvik"), court)
    return f


def _with_rows_for(values: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    """Add empty rows for upcoming game dates so running totals exist for them too."""
    blank = pd.concat([f[["season", "date", f"{n}_id"]].rename(columns={f"{n}_id": "team_id"})
                       for n in ("home", "away")]).assign(luck=0.0, games=0.0)
    return pd.concat([values, blank], ignore_index=True)


def _pick(f: pd.DataFrame, table: pd.DataFrame, column: str, side: str) -> np.ndarray:
    keys = ["season", "team_id", "date"]
    return f[["season", f"{side}_id", "date"]].rename(columns={f"{side}_id": "team_id"}).merge(
        table[[*keys, column]], on=keys, how="left")[column].fillna(0.0).to_numpy()


def _home_extra(games: pd.DataFrame, ratings: pd.DataFrame, league: pd.DataFrame,
                f: pd.DataFrame) -> np.ndarray:
    """How much better than the usual home edge a team does at home, compared with its away form.

    Uses Elo gaps as the expectation, across all earlier seasons, shrunk hard towards zero.
    """
    done = games[(games["status"] == "final") & games["home_d1"] & games["away_d1"]
                 & ~games["neutral"]].sort_values(["date", "game_id"])
    elo = context.elo_ratings(games).set_index("game_id")["elo_diff"]
    margin = (done["home_score"] - done["away_score"]).astype("float64")
    surprise = (margin - done["game_id"].map(elo) / 25).clip(-25, 25)
    rows = pd.concat([
        pd.DataFrame({"team_id": done["home_id"], "date": done["date"], "home": surprise,
                      "n_home": 1.0, "away": 0.0, "n_away": 0.0}),
        pd.DataFrame({"team_id": done["away_id"], "date": done["date"], "home": 0.0,
                      "n_home": 0.0, "away": -surprise, "n_away": 1.0}),
    ])
    daily = rows.groupby(["team_id", "date"]).sum().sort_index()
    total = daily.groupby(level="team_id").cumsum().reset_index()
    left = f[["date", "home_id"]].rename(columns={"home_id": "team_id"})
    found = context.latest_before(left, total, ["home", "n_home", "away", "n_away"],
                                  ["team_id"]).fillna(0.0)
    extra = (found["home"] / (found["n_home"] + 40) - found["away"] / (found["n_away"] + 40)) / 2
    return (extra * ~f["neutral"]).to_numpy()


def _add_torvik(f: pd.DataFrame, torvik: pd.DataFrame | None, court: pd.Series) -> pd.DataFrame:
    """Margin and total implied by Torvik's ratings. `as_of` is the first usable date."""
    if torvik is None or torvik.empty:
        return f.assign(torvik_margin=np.nan, torvik_total=np.nan)
    t = torvik[["season", "team_id", "as_of", "adjoe", "adjde", "adjt"]].copy()
    t = t.sort_values("as_of")
    average = t.groupby("as_of")[["adjoe", "adjt"]].mean()
    values = {}
    for n in ("home", "away"):
        left = f[["season", "date", f"{n}_id"]].rename(columns={f"{n}_id": "team_id"})
        order = left.reset_index().sort_values("date")
        found = pd.merge_asof(order, t, left_on="date", right_on="as_of",
                              by=["season", "team_id"], tolerance=pd.Timedelta(days=10))
        values[n] = found.set_index("index").loc[f.index]
    h, a = values["home"], values["away"]
    base = average.reindex(h["as_of"])
    points, tempo = base["adjoe"].to_numpy(), base["adjt"].to_numpy()
    pace = h["adjt"] * a["adjt"] / tempo
    home = h["adjoe"] * a["adjde"] / points * (1 + 0.014 * court)
    away = a["adjoe"] * h["adjde"] / points * (1 - 0.014 * court)
    f["torvik_margin"] = (home - away) * pace / 100
    f["torvik_total"] = (home + away) * pace / 100
    return f
