"""Command line: `python -m pipeline <command>`."""

from __future__ import annotations

import argparse
import logging
import sys

from pipeline import build, config, quality
from pipeline.sources.base import SourceUnavailable
from pipeline.sources.cbbd import CBBD


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("budget", help="show CollegeBasketballData calls used this month")
    commands.add_parser("teams", help="regenerate the team id table")
    run = commands.add_parser("build", help="download, build tables, write the quality report")
    run.add_argument("--from-season", type=int, default=config.FIRST_SEASON)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    cbbd = CBBD()
    try:
        info = cbbd.account()
        print(f"CollegeBasketballData calls this month: {info['usedCalls']} of "
              f"{info['monthlyLimit']} (we stop at {cbbd.budget.cap})")
    except Exception as error:  # the key is optional once the reference files exist
        print(f"CollegeBasketballData account not readable: {error}", file=sys.stderr)
        if args.command == "budget":
            return 1

    if args.command == "teams":
        table = build.refresh_team_table(config.all_seasons())
        print(f"{len(table.teams)} teams, {len(table.names)} source names")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
