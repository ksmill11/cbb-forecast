"""Command line: `python -m pipeline <command>`."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, datetime

import pandas as pd
import requests

from pipeline import build, config, geo, quality
from pipeline.evaluate import betting, grade, openers, players, report
from pipeline.export import live, live_players, site
from pipeline.features.build import build_features
from pipeline.models import cover
from pipeline.models.game import GameModel, MissingInputs
from pipeline.models.players import PlayerModel
from pipeline.models.train import FOLDER, train
from pipeline.sources import availability
from pipeline.sources.base import SourceUnavailable
from pipeline.sources.cbbd import CBBD
from pipeline.sources.overrides import load_overrides
from pipeline.teams import TeamTable


def show_budget() -> bool:
    cbbd = CBBD()
    try:
        info = cbbd.account()
    except (requests.RequestException, SourceUnavailable) as error:
        print(f"CollegeBasketballData account not readable: {error}", file=sys.stderr)
        return False
    print(f"CollegeBasketballData calls this month: {info['usedCalls']} of "
          f"{info['monthlyLimit']} (we stop at {cbbd.budget.cap})")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("budget", help="show CollegeBasketballData calls used this month")
    commands.add_parser("teams", help="regenerate the team id table")
    commands.add_parser("places", help="regenerate city locations (needs the `geo` extra)")
    run = commands.add_parser("build", help="download, build tables, write the quality report")
    run.add_argument("--from-season", type=int, default=config.FIRST_SEASON)
    commands.add_parser("features", help="calculate ratings and features for every game")
    test = commands.add_parser("backtest", help="score the model on past seasons")
    test.add_argument("--open-final-test", action="store_true", help="can only be done once")
    who = commands.add_parser("players", help="score the player stat lines on past seasons")
    who.add_argument("--open-final-test", action="store_true", help="can only be done once")
    commands.add_parser("openers", help="save current lines and make paper picks on new ones")
    commands.add_parser("train", help="train the published model on all finished seasons")
    commands.add_parser("predict", help="log predictions for games that have not started")
    commands.add_parser("ratings", help="update the team ratings shown on the website")
    commands.add_parser("betting", help="replay past seasons against the betting lines")
    commands.add_parser("site", help="write the data files for the website")
    commands.add_parser("grade", help="score the live predictions that have finished")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.command in ("budget", "teams", "build") and not show_budget():
        if args.command == "budget":
            return 1

    if args.command == "teams":
        table = build.refresh_team_table(config.all_seasons())
        print(f"{len(table.teams)} teams, {len(table.names)} source names")
    elif args.command == "places":
        missing = geo.write_places(pd.read_parquet(config.TABLES / "games.parquet"))
        print(f"{len(missing)} cities not found: {missing}")
    elif args.command == "build":
        seasons = [s for s in config.all_seasons() if s >= args.from_season]
        try:
            tables, notes = build.build(seasons)
        except SourceUnavailable as error:
            print(f"FAILED: a required source is unavailable: {error}", file=sys.stderr)
            return 1
        found = quality.report(tables, notes)
        for name, frame in tables.items():
            print(f"{name:13} {len(frame):>9,} rows")
        for item in notes.unavailable:
            print(f"WARNING {item}", file=sys.stderr)
        for item in found:
            print(f"PROBLEM {item}", file=sys.stderr)
        return 1 if found else 0
    elif args.command == "features":
        tables = build.read_tables()
        today = pd.Timestamp.now(config.EASTERN).tz_localize(None).normalize()
        tables["games"] = tables["games"][tables["games"]["date"] < today]
        features, ratings = build_features(tables, config.all_seasons())
        config.FEATURES.mkdir(parents=True, exist_ok=True)
        features.to_parquet(config.FEATURES / "games.parquet", index=False)
        ratings.to_parquet(config.FEATURES / "ratings.parquet", index=False)
        print(f"{len(features):,} games, {len(ratings):,} dated team ratings")
    elif args.command == "backtest":
        features = pd.read_parquet(config.FEATURES / "games.parquet")
        print(report.run(features, build.read_tables(), args.open_final_test))
    elif args.command == "players":
        features = pd.read_parquet(config.FEATURES / "games.parquet")
        print(players.run(build.read_tables(), features, args.open_final_test))
    elif args.command == "train":
        model = train(pd.read_parquet(config.FEATURES / "games.parquet"),
                      build.read_tables()["lines"])
        who = players.train(build.read_tables(),
                            pd.read_parquet(config.FEATURES / "games.parquet"))
        print(f"{who.version}, trained on games through {who.trained_through}")
        print(f"{model.version}, trained on games through {model.trained_through}")
    elif args.command == "predict":
        tables, now = build.read_tables(), datetime.now(UTC)
        today = pd.Timestamp(now).tz_convert(config.EASTERN).tz_localize(None).normalize()
        manual = load_overrides()
        listed = availability.combine(manual, availability.Availability().reports(),
                                      tables["player_games"], today)
        print(f"{len(listed) - len(manual)} players listed in conference availability reports")
        features = live.upcoming(tables, now, listed=listed)
        try:
            rows = live.predict(tables, GameModel.load(FOLDER), now, features)
        except MissingInputs as error:
            # The last good predictions stay in use, and the website shows how old they are.
            availability.warn(f"No new predictions: {error}")
            return 0
        path = live.write_log(live.suggest(rows, live.read_log(), cover.load(FOLDER)))
        lines = live_players.predict(tables, features, rows, PlayerModel.load(players.FOLDER),
                                     listed)
        live_players.write_log(lines)
        print(f"player stat lines for {len(lines)} of today's games")
        flagged = sum(bool(r["disagrees"]) for r in rows)
        print(f"logged {len(rows)} games to {path}, {flagged} of them 2+ points from the line"
              if path else "no upcoming games to log")
    elif args.command == "ratings":
        live.upcoming(build.read_tables(), datetime.now(UTC))  # saves them for the website
        print("ratings updated")
    elif args.command == "openers":
        source, now = CBBD(), datetime.now(UTC)
        source.account()  # free, and keeps the monthly count right on a fresh machine
        looks = openers.read()
        rows = openers.look(live.read_log(), source.lines_soon(now), now, cover.load(FOLDER),
                            set(looks["game_id"]) if len(looks) else set(), TeamTable.read())
        openers.write(rows)
        print(f"{len(rows)} lines saved, {sum(r['first'] for r in rows)} seen for the first time, "
              f"{sum(r['pick'] is not None for r in rows)} paper picks")
    elif args.command == "betting":
        features = pd.read_parquet(config.FEATURES / "games.parquet")
        print(betting.run(features, build.read_tables()["lines"]))
    elif args.command == "site":
        print(site.run(live.read_log(), build.read_tables()))
    elif args.command == "grade":
        log, tables = live.read_log(), build.read_tables()
        print(grade.write_report(log, tables))
        print(grade.suggestions_page(log, tables))
        print(openers.verdict(openers.write_page(tables["games"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
