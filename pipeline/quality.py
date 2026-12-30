"""Data quality report. Problems that would corrupt a model fail; the rest is reported."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from pipeline import config
from pipeline.build import Notes


def season_summary(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    games = t["games"]
    finals = games[games["status"] == "final"]
    by = finals.groupby("season")
    out = pd.DataFrame({
        "teams": t["team_seasons"].groupby("season").size(),
        "finished": by.size(),
        "d1_vs_d1": (finals["home_d1"] & finals["away_d1"]).groupby(finals["season"]).sum(),
        "neutral": by["neutral"].sum(),
        "overtime": (finals["overtimes"] > 0).groupby(finals["season"]).sum(),
    })
    not_played = games[games["status"].isin(["postponed", "canceled", "unreported"])]
    out["not_played"] = not_played.groupby("season").size()
    for name, table in (("team_box", "team_games"), ("player_box", "player_games")):
        have = t[table].groupby("season")["game_id"].nunique()
        out[f"no_{name}"] = out["finished"] - have
    return out.fillna(0).astype(int)


def box_checks(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Do the box scores add up? Counts of team-games that do not."""
    team = t["team_games"]
    finals = t["games"].loc[t["games"]["status"] == "final",
                            ["game_id", "home_id", "home_score", "away_score"]]
    official = team.merge(finals, on="game_id")
    score = official["home_score"].where(official["team_id"] == official["home_id"],
                                         official["away_score"])
    shots = 2 * team["fgm"] + team["fg3m"] + team["ftm"]

    players = t["player_games"].groupby(["game_id", "team_id"]).agg(
        minutes=("min", "sum"), points=("pts", "sum")).reset_index()
    joined = team[["game_id", "team_id", "season", "pts", "overtimes"]].merge(
        players, on=["game_id", "team_id"])
    expected = 200 + 25 * joined["overtimes"].astype(float)
    return pd.DataFrame({
        "team_games": team.groupby("season").size(),
        "score_differs": (official["pts"] != score).groupby(official["season"]).sum(),
        "shots_do_not_add_up": (shots != team["pts"]).fillna(False)
        .groupby(team["season"]).sum(),
        "missing_stats": team["fga"].isna().groupby(team["season"]).sum(),
        "player_points_differ": (joined["points"] != joined["pts"]).fillna(True)
        .groupby(joined["season"]).sum(),
        "minutes_off_by_5+": ((joined["minutes"] - expected).abs() > 5)
        .groupby(joined["season"]).sum(),
    }).fillna(0).astype(int)


def line_checks(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Coverage of the betting-line benchmark. A sign error would show as a huge error."""
    if "lines" not in t:
        return pd.DataFrame()
    finals = t["games"].query("status == 'final' and home_d1 and away_d1")
    spread = t["lines"].dropna(subset=["spread"]).groupby("game_id")["spread"].median()
    total = t["lines"].dropna(subset=["total"]).groupby("game_id")["total"].median()
    margin = (finals["home_score"] - finals["away_score"]).astype(float)
    line = finals["game_id"].map(spread).astype(float)
    points = (finals["home_score"] + finals["away_score"]).astype(float)
    season = finals["season"]
    return pd.DataFrame({
        "d1_games": finals.groupby("season").size(),
        "with_spread_%": (line.notna().groupby(season).mean() * 100).round(1),
        "spread_error": (margin + line).abs().groupby(season).mean().round(2),
        "total_error": (points - finals["game_id"].map(total).astype(float)).abs()
        .groupby(season).mean().round(2),
        "favourite_won_%": ((margin * line < 0)[line.abs() > 0].groupby(season).mean() * 100)
        .round(1),
    })


def torvik_timing(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """On days a team played, does Torvik's win-loss record include that day's game?

    We rely on the answer being yes: it is why ratings are only used from the next day.
    """
    if "torvik" not in t:
        return pd.DataFrame()
    finals = t["games"][t["games"]["status"] == "final"]
    everyone = _games_played(finals)
    division_one = _games_played(finals[finals["home_d1"] & finals["away_d1"]])
    keys = ["season", "team_id", "date"]
    played = everyone.merge(division_one, on=keys, suffixes=("", "_d1"))
    rated = t["torvik"][["season", "team_id", "rated_through", "record"]]
    joined = played.merge(rated, left_on=keys, right_on=["season", "team_id", "rated_through"])
    count = joined["record"].str.split("-", expand=True).astype(int).sum(axis=1)
    season = joined["season"]
    # Before 2020 the records leave out games against teams outside Division I.
    d1_only = season < 2020
    through = joined["through"].where(~d1_only, joined["through_d1"])
    today = joined["today"].where(~d1_only, joined["today_d1"])
    return pd.DataFrame({
        "team_game_days": joined.groupby("season").size(),
        "includes_that_day_%": ((count == through).groupby(season).mean() * 100).round(1),
        "excludes_that_day_%": ((count == through - today).groupby(season).mean() * 100).round(1),
        "includes_later_games_%": ((count > through).groupby(season).mean() * 100).round(1),
    })


def _games_played(finals: pd.DataFrame) -> pd.DataFrame:
    """For each team and game day: games that day, and games so far including that day."""
    long = pd.concat([
        finals[["season", "date", side]].rename(columns={side: "team_id"})
        for side in ("home_id", "away_id")
    ])
    out = long.groupby(["season", "team_id", "date"]).size().rename("today").reset_index()
    out["through"] = out.groupby(["season", "team_id"])["today"].cumsum()
    return out


def problems(t: dict[str, pd.DataFrame]) -> list[str]:
    """Reasons to stop."""
    found = []
    games, team, players = t["games"], t["team_games"], t["player_games"]
    if games["game_id"].duplicated().any():
        found.append("duplicate games")
    if team.duplicated(["game_id", "team_id"]).any():
        found.append("duplicate team box scores")
    if players.duplicated(["game_id", "team_id", "player_id"]).any():
        found.append("duplicate player box scores")
    finals = games[games["status"] == "final"]
    if (finals["home_score"] == finals["away_score"]).any() or finals["home_score"].isna().any():
        found.append("finished games that are tied or have no score")
    neither = int((~finals["home_d1"] & ~finals["away_d1"]).sum())
    if neither:
        found.append(f"{neither} finished games without a Division I team")
    for name in ("games", "team_games", "player_games"):
        if (t[name]["as_of"] <= t[name]["date"]).any():
            found.append(f"{name}: as_of must be after the game date")
    if "torvik" in t and (t["torvik"]["as_of"] <= t["torvik"]["rated_through"]).any():
        found.append("torvik: as_of must be after the rating date")
    timing = torvik_timing(t)
    if len(timing) and (timing["includes_later_games_%"] > 2).any():
        found.append("torvik: records contain games from after the rating date; possible leak")
    if len(timing) and (timing["includes_that_day_%"] < 95).any():
        found.append("torvik: rating dates no longer behave as expected")
    lines = line_checks(t)
    if len(lines) and (lines["favourite_won_%"] < 60).any():
        found.append("betting lines: favourites lose too often, so a sign may be flipped")
    return found


def _markdown(frame: pd.DataFrame) -> str:
    frame = frame.reset_index()
    rows = [[f"{v:g}" if isinstance(v, float) else str(v) for v in row]
            for row in frame.itertuples(index=False)]
    lines = [list(frame.columns), ["---:"] * len(frame.columns), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def report(t: dict[str, pd.DataFrame], notes: Notes, path: Path | None = None) -> list[str]:
    path = path or config.ROOT / "docs" / "data-quality.md"
    found = problems(t)
    listed = [f"- {item}" for item in found] or ["None."]
    missing = [f"- {item}" for item in notes.unavailable] or ["None."]
    dropped = [f"- {k}: {v}" for k, v in notes.dropped.items()] or ["None."]
    added = [f"- {k}: {v}" for k, v in notes.added.items()] or ["None."]
    text = "\n".join([
        "# Data quality report", "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `python -m pipeline build`. "
        "A season is named by the year it ends in.", "",
        "## Problems that must be fixed", *listed, "",
        "## Sources missing or out of date", *missing, "",
        "## Rows left out on purpose", *dropped, "",
        "## Rows added from a second source", *added, "",
        "## Games", _markdown(season_summary(t)), "",
        "## Do the box scores add up?",
        "Counts of team-games. Two per game.", "", _markdown(box_checks(t)), "",
        "## Betting lines (benchmark only, never a model input)",
        "Division I games. Errors are average points missed by the median line.", "",
        _markdown(line_checks(t)), "",
        "## Torvik rating dates",
        "A rating dated D already includes games on D, so we only use it from D + 1.",
        "Checked by comparing each rating's win-loss record with our own game list.", "",
        _markdown(torvik_timing(t)), "",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return found
