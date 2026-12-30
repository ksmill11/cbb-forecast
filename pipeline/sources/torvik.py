"""Bart Torvik's daily team ratings, from the per-season archive the site offers for bulk use.

The site's robots.txt asks for 10 seconds between requests and disallows its .json paths and
interactive pages. This module only ever requests the season zip files.

TIMING: a row dated D is calculated after the games on D (its win-loss record already includes
them), so it is first usable for games on D + 1. `load` turns `date` into an `as_of` column that
means "may be used for games on or after this date". Never join on the original date.
"""

from __future__ import annotations

import io
import zipfile

import pandas as pd

from pipeline.config import current_season
from pipeline.sources.base import Source

URL = "https://barttorvik.com/timemachine/bundles/{season}_team_results_daily.zip"
COLUMNS = ["date", "team", "conf", "record", "adjoe", "adjde", "barthag", "adjt", "sos", "wab"]


def _is_zip(body: bytes) -> None:
    if not zipfile.is_zipfile(io.BytesIO(body)):
        raise ValueError("not a zip file")


class Torvik(Source):
    name = "torvik"
    min_interval = 10.0

    def load(self, season: int, max_age_hours: float = 12) -> pd.DataFrame:
        fetched = self.download(
            URL.format(season=season),
            f"{season}_team_results_daily.zip",
            max_age_hours=max_age_hours if season >= current_season() else None,
            validate=_is_zip,
        )
        with zipfile.ZipFile(fetched.path) as archive:
            name = next(n for n in archive.namelist() if n.endswith(".csv"))
            with archive.open(name) as handle:
                raw = pd.read_csv(handle)
        return parse_daily(raw, season)


def parse_daily(raw: pd.DataFrame, season: int) -> pd.DataFrame:
    missing = set(COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"torvik {season}: missing columns {sorted(missing)}")
    out = raw[COLUMNS].copy()
    rated_through = pd.to_datetime(out.pop("date").astype(str), format="%Y%m%d").astype(
        "datetime64[ns]")
    out.insert(0, "season", season)
    out.insert(1, "rated_through", rated_through)
    out.insert(2, "as_of", rated_through + pd.Timedelta(days=1))
    # After the title game the site switches to next season's preseason ratings, still under the
    # old season's name. They show up as teams with no games played; drop them.
    no_games = out["record"] == "0-0"
    return out[~(no_games & (rated_through >= f"{season}-02-01"))].reset_index(drop=True)
