"""Turn raw source files into the tidy tables everything else reads.

Every table that can feed a feature has an `as_of` date: the first game date it may be used for.
Results and box scores from date D have as_of D + 1.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pandas as pd

from pipeline import config
from pipeline.sources.base import SourceUnavailable
from pipeline.sources.cbbd import CBBD
from pipeline.sources.hoopr import HoopR
from pipeline.sources.torvik import Torvik
from pipeline.teams import TeamTable, UnmatchedTeam, build_team_table

log = logging.getLogger(__name__)
ONE_DAY = pd.Timedelta(days=1)
OCCASIONAL_GAMES = 5

STATUS = {
    "STATUS_FINAL": "final",
    "STATUS_SCHEDULED": "scheduled",
    "STATUS_POSTPONED": "postponed",
    "STATUS_CANCELED": "canceled",
    "STATUS_FORFEIT": "canceled",
}

BOX = {
    "field_goals_made": "fgm", "field_goals_attempted": "fga",
    "three_point_field_goals_made": "fg3m", "three_point_field_goals_attempted": "fg3a",
    "free_throws_made": "ftm", "free_throws_attempted": "fta",
    "offensive_rebounds": "oreb", "defensive_rebounds": "dreb",
    "assists": "ast", "steals": "stl", "blocks": "blk", "fouls": "pf",
}


@dataclass
class Notes:
    """Anything dropped or missing, so the quality report can show it."""

    unavailable: list[str] = field(default_factory=list)
    dropped: dict[str, int] = field(default_factory=dict)
    added: dict[str, int] = field(default_factory=dict)


def games_table(schedule: pd.DataFrame, division_one: dict[int, set[int]],
                today: pd.Timestamp | None = None) -> pd.DataFrame:
    """One row per game with two known teams. `division_one` maps season to team ids."""
    today = today or pd.Timestamp.now(config.EASTERN).tz_localize(None).normalize()
    known = schedule[(schedule["home_id"] > 0) & (schedule["away_id"] > 0)]
    status = known["status_type_name"].map(STATUS)
    unmapped = known.loc[status.isna(), "status_type_name"].unique().tolist()
    if unmapped:
        log.warning("games with status %s treated as in progress", unmapped)
    status = status.fillna("in_progress")
    final = status == "final"
    regulation = known["format_regulation_periods"].fillna(2)
    date = pd.to_datetime(known["game_date"]).astype("datetime64[ns]")
    # Listed as scheduled, but long past: it was never played or never reported.
    status = status.mask((status == "scheduled") & (date < today - 3 * ONE_DAY), "unreported")
    d1 = {(season, team) for season, teams in division_one.items() for team in teams}
    return pd.DataFrame({
        "game_id": known["game_id"].astype("int64"),
        "season": known["season"].astype("int64"),
        "date": date,
        "as_of": date + ONE_DAY,
        "tip_utc": pd.to_datetime(known["date"], utc=True, format="ISO8601"),
        "tip_known": known["time_valid"].fillna(False).astype(bool),
        "status": status,
        "postseason": known["season_type"] == 3,
        "neutral": known["neutral_site"].fillna(False).astype(bool),
        "conference_game": known["conference_competition"].fillna(False).astype(bool),
        "home_id": known["home_id"].astype("int64"),
        "away_id": known["away_id"].astype("int64"),
        "home_name": known["home_location"],
        "away_name": known["away_location"],
        "home_score": known["home_score"].where(final).astype("Float64").astype("Int64"),
        "away_score": known["away_score"].where(final).astype("Float64").astype("Int64"),
        "overtimes": (known["status_period"] - regulation).clip(lower=0).where(final)
        .astype("Int64"),
        "home_d1": [k in d1 for k in zip(known["season"], known["home_id"], strict=True)],
        "away_d1": [k in d1 for k in zip(known["season"], known["away_id"], strict=True)],
        "venue_id": known["venue_id"].astype("Float64").astype("Int64"),
        "venue_city": known["venue_address_city"],
        "venue_state": known["venue_address_state"],
        "note": known["notes_headline"],
    }).sort_values(["date", "game_id"]).reset_index(drop=True)


def add_missing_games(games: pd.DataFrame, api: pd.DataFrame, teams: TeamTable) -> pd.DataFrame:
    """Add finished Division I games the bulk files lack. They have scores but no box scores."""
    extra = api[(api["status"] == "final") & ~api["game_id"].isin(games["game_id"])].copy()
    extra["home_id"] = teams.match_cbbd(extra["home_id"])
    extra["away_id"] = teams.match_cbbd(extra["away_id"])
    extra = extra.dropna(subset=["home_id", "away_id", "home_score", "away_score"])
    if extra.empty:
        return games
    date = _eastern_date(extra["start_utc"])
    names = teams.teams.set_index("team_id")["name"]
    rows = pd.DataFrame({
        "game_id": extra["game_id"], "season": extra["season"], "date": date,
        "as_of": date + ONE_DAY, "tip_utc": extra["start_utc"], "tip_known": True,
        "status": "final", "postseason": extra["postseason"], "neutral": extra["neutral"],
        "conference_game": extra["conference_game"],
        "home_id": extra["home_id"].astype("int64"), "away_id": extra["away_id"].astype("int64"),
        "home_name": extra["home_id"].map(names), "away_name": extra["away_id"].map(names),
        "home_score": extra["home_score"].astype("Int64"),
        "away_score": extra["away_score"].astype("Int64"),
        "overtimes": (extra["periods"] - 2).clip(lower=0).astype("Int64"),
        "home_d1": True, "away_d1": True,
        "venue_id": pd.array([pd.NA] * len(extra), dtype="Int64"),
        "venue_city": extra["venue_city"], "venue_state": extra["venue_state"],
        "note": "score from CollegeBasketballData; no box score",
    })
    return pd.concat([games, rows], ignore_index=True).sort_values(
        ["date", "game_id"]).reset_index(drop=True)


def _eastern_date(utc: pd.Series) -> pd.Series:
    return (utc.dt.tz_convert(config.EASTERN).dt.tz_localize(None).dt.normalize()
            .astype("datetime64[ns]"))


def _finals(box: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Attach date, as_of and overtimes from the games table, keeping only finished games."""
    finals = games.loc[games["status"] == "final",
                       ["game_id", "date", "as_of", "overtimes"]]
    return box.drop(columns=["game_date"]).merge(finals, on="game_id", validate="many_to_one")


def team_games_table(box: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """One row per team per finished game."""
    rows = _finals(box, games)
    out = rows[["game_id", "season", "date", "as_of", "team_id", "opponent_team_id",
                "team_score", "opponent_team_score", "overtimes"]].rename(columns={
                    "opponent_team_id": "opp_id", "team_score": "pts",
                    "opponent_team_score": "opp_pts"})
    out["is_home"] = rows["team_home_away"] == "home"
    for source, name in BOX.items():
        out[name] = pd.to_numeric(rows[source], errors="coerce").astype("Float64")
    # `turnovers` leaves out team turnovers; `total_turnovers` includes them.
    out["tov"] = pd.to_numeric(rows["total_turnovers"], errors="coerce").astype("Float64")
    # Some games only have a score. Blank their stats so zeros are never read as real.
    no_stats = out["fga"].fillna(0) == 0
    out.loc[no_stats, [*BOX.values(), "tov"]] = pd.NA
    return out.sort_values(["date", "game_id", "team_id"]).reset_index(drop=True)


def player_games_table(box: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """One row per player per finished game, including listed players who did not play."""
    rows = _finals(box, games)
    out = rows[["game_id", "season", "date", "as_of", "team_id", "opponent_team_id",
                "athlete_id", "athlete_display_name", "athlete_position_abbreviation",
                "minutes"]].rename(columns={
                    "opponent_team_id": "opp_id", "athlete_id": "player_id",
                    "athlete_display_name": "player", "minutes": "min",
                    "athlete_position_abbreviation": "position"})
    out["starter"] = rows["starter"].fillna(False).astype(bool)
    out["played"] = rows["minutes"].fillna(0) > 0
    for source, name in {**BOX, "points": "pts", "turnovers": "tov"}.items():
        out[name] = pd.to_numeric(rows[source], errors="coerce").astype("Float64")
    out = out.dropna(subset=["player_id"])  # a handful of blank entries
    return out.sort_values(["date", "game_id", "team_id", "player_id"]).reset_index(drop=True)


RIM = ["LayUpShot", "DunkShot", "TipShot"]


def rim_table(shots: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Shots at the rim (layups, dunks, tip-ins) per team and game, from play-by-play."""
    field = shots[shots["type_text"] != "MadeFreeThrow"]
    rim = field[field["type_text"].isin(RIM)]
    keys = ["game_id", "team_id"]
    out = field.groupby(keys).size().rename("pbp_fga").to_frame()
    out["rim_fga"] = rim.groupby(keys).size()
    out["rim_fgm"] = rim[rim["scoring_play"]].groupby(keys).size()
    out = out.fillna(0).astype(int).reset_index()
    finals = games.loc[games["status"] == "final", ["game_id", "season", "date", "as_of"]]
    return out.merge(finals, on="game_id").sort_values(["date", *keys]).reset_index(drop=True)


def torvik_table(daily: pd.DataFrame, teams: TeamTable) -> pd.DataFrame:
    out = daily.copy()
    out.insert(1, "team_id", teams.match_names("torvik", out["team"]))
    return out.drop(columns="team")


def lines_table(lines: pd.DataFrame, games: pd.DataFrame, teams: TeamTable) -> pd.DataFrame:
    """Match betting lines to our games by teams and date. BENCHMARK ONLY, never a feature.

    If the source lists the teams the other way round (neutral sites), the spread is flipped so it
    is always from our home team's side: negative means our home team is favoured.
    """
    left = lines.copy()
    left["home"] = teams.match_cbbd(left["home_cbbd_id"])
    left["away"] = teams.match_cbbd(left["away_cbbd_id"])
    left = left.dropna(subset=["home", "away"])
    left["line_date"] = _eastern_date(left["start_utc"])
    left["low"] = left[["home", "away"]].min(axis=1).astype("int64")
    left["high"] = left[["home", "away"]].max(axis=1).astype("int64")
    right = games[["game_id", "season", "date", "home_id", "away_id"]].copy()
    right["low"] = right[["home_id", "away_id"]].min(axis=1)
    right["high"] = right[["home_id", "away_id"]].max(axis=1)
    pairs = left.merge(right, on=["season", "low", "high"])
    pairs["gap"] = (pairs["line_date"] - pairs["date"]).abs()
    pairs = pairs[pairs["gap"] <= ONE_DAY].sort_values("gap")
    pairs = pairs.drop_duplicates(["cbbd_game_id", "provider"])
    pairs = pairs.drop_duplicates(["game_id", "provider"])

    flip = pairs["home"] != pairs["home_id"]
    for column in ("spread", "spread_open"):
        values = pd.to_numeric(pairs[column], errors="coerce").astype("Float64")
        pairs[column] = values.mask(flip, -values)
    home, away = pairs["home_moneyline"], pairs["away_moneyline"]
    pairs["home_moneyline"], pairs["away_moneyline"] = home.mask(flip, away), away.mask(flip, home)
    return pairs[["game_id", "season", "date", "provider", "spread", "total", "home_moneyline",
                  "away_moneyline", "spread_open", "total_open", "seen_at"]
                 ].sort_values(["date", "game_id", "provider"]).reset_index(drop=True)


# Seasons in which CollegeBasketballData lists some neutral-site spreads the wrong way round. Where
# one team was a clear favourite, 1% to 11% of them were backwards; at home sites almost none were.
# A close game cannot be checked, so every neutral-site spread in these seasons is left out.
BACKWARDS = {2017, 2018, 2019, 2020, 2021, 2022, 2023, 2026}


def drop_unreliable_spreads(lines: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    neutral = games.loc[games["neutral"].astype(bool), "game_id"]
    bad = lines["season"].isin(BACKWARDS) & lines["game_id"].isin(neutral)
    out = lines.copy()
    out.loc[bad, ["spread", "spread_open", "home_moneyline", "away_moneyline"]] = pd.NA
    return out


def check_division_one(schedule: pd.DataFrame, d1: set[int], torvik_ids: set[int],
                       season: int) -> None:
    """Torvik also rates schools that join later or sat a season out (2020-21).

    That is fine if they only appear as an occasional opponent, but a team with a real Division I
    schedule must be on our list.
    """
    finals = schedule[schedule["status_type_name"] == "STATUS_FINAL"]
    played = pd.concat([finals["home_id"], finals["away_id"]]).value_counts()
    playing = set(played[played > OCCASIONAL_GAMES].index)
    unexplained = (torvik_ids - d1) & playing
    if unexplained or d1 - torvik_ids:
        raise UnmatchedTeam(f"{season}: Division I lists disagree. Torvik only and playing: "
                            f"{sorted(unexplained)}; not rated by Torvik: "
                            f"{sorted(d1 - torvik_ids)}")


def division_one_from_crosswalk(crosswalk: pd.DataFrame, season: int,
                                teams: TeamTable) -> pd.DataFrame:
    """Fallback Division I list for when CollegeBasketballData cannot be read."""
    found = crosswalk.dropna(subset=["espn_team_id"])
    ids = found["espn_team_id"].astype("int64")
    known = teams.teams.set_index("team_id")
    unknown = sorted(set(ids) - set(known.index))
    if unknown:
        raise UnmatchedTeam(f"{season}: team ids not in reference/teams.csv: {unknown}")
    return pd.DataFrame({
        "season": season,
        "team_id": ids,
        "cbbd_id": ids.map(known["cbbd_id"]),
        "school": ids.map(known["name"]),
        "abbreviation": ids.map(known["abbreviation"]),
        "conference": found["espn_conference"],
        "venue_id": pd.NA,
    })


def refresh_team_table(seasons: list[int]) -> TeamTable:
    cbbd, hoopr = CBBD(), HoopR()
    table = build_team_table(
        pd.concat([cbbd.teams(s) for s in seasons]),
        pd.concat([hoopr.load("crosswalk", s) for s in seasons]),
        pd.read_csv(config.MANUAL / "team_aliases.csv"),
    )
    table.write()
    return table


def build(seasons: list[int]) -> tuple[dict[str, pd.DataFrame], Notes]:
    """Build and save every table. Only the main game files are required to succeed."""
    teams, notes = TeamTable.read(), Notes()
    hoopr, torvik, cbbd = HoopR(), Torvik(), CBBD()
    parts: dict[str, list[pd.DataFrame]] = {
        k: [] for k in ("games", "team_games", "player_games", "team_seasons", "torvik", "lines",
                          "rim", "rosters", "recruiting")
    }

    for season in seasons:
        schedule = hoopr.load("schedule", season)
        placeholders = int(((schedule["home_id"] <= 0) | (schedule["away_id"] <= 0)).sum())
        if placeholders:
            notes.dropped[f"{season}: games with teams still to be decided"] = placeholders

        try:
            d1 = cbbd.teams(season)
            d1.insert(1, "team_id", d1.pop("espn_id"))
        except SourceUnavailable as error:
            notes.unavailable.append(f"{season}: {error}; using the bulk files' team list")
            d1 = division_one_from_crosswalk(hoopr.load("crosswalk", season), season, teams)
        parts["team_seasons"].append(d1)
        d1_ids = set(d1["team_id"])

        games = games_table(schedule, {season: d1_ids})
        try:
            before = len(games)
            games = add_missing_games(games, cbbd.games(season), teams)
            if len(games) > before:
                notes.added[f"{season}: games missing from the bulk files"] = len(games) - before
        except SourceUnavailable as error:
            notes.unavailable.append(f"{season}: {error}")
        parts["games"].append(games)
        parts["team_games"].append(team_games_table(hoopr.load("team_box", season), games))
        parts["player_games"].append(player_games_table(hoopr.load("player_box", season), games))

        try:
            rated = torvik_table(torvik.load(season), teams)
            check_division_one(schedule, d1_ids, set(rated["team_id"]), season)
            parts["torvik"].append(rated)
        except SourceUnavailable as error:
            notes.unavailable.append(f"{season}: {error}")
        try:
            columns = ["game_id", "team_id", "type_text", "scoring_play"]
            parts["rim"].append(rim_table(hoopr.load("shots", season, columns=columns), games))
        except SourceUnavailable as error:
            notes.unavailable.append(f"{season}: {error}")
        try:
            parts["rosters"].append(cbbd.rosters(season).query("team_id in @d1_ids"))
            classes = cbbd.recruiting(season)
            classes["team_id"] = teams.match_cbbd(classes.pop("cbbd_id"))
            parts["recruiting"].append(classes.dropna().astype({"team_id": "int64"}))
        except SourceUnavailable as error:
            notes.unavailable.append(f"{season}: {error}")
        try:
            parts["lines"].append(lines_table(cbbd.lines(season), games, teams))
        except SourceUnavailable as error:
            notes.unavailable.append(f"{season}: {error}")

    for source in (hoopr, torvik, cbbd):
        notes.unavailable += [f"{source.name}: using an older copy of {f}" for f in source.stale]

    tables = {k: pd.concat(v, ignore_index=True) for k, v in parts.items() if v}
    if "lines" in tables:
        tables["lines"] = drop_unreliable_spreads(tables["lines"], tables["games"])
    config.TABLES.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_parquet(config.TABLES / f"{name}.parquet", index=False)
    return tables, notes


def read_tables() -> dict[str, pd.DataFrame]:
    """The tables saved by the last `build`."""
    return {p.stem: pd.read_parquet(p) for p in sorted(config.TABLES.glob("*.parquet"))}
