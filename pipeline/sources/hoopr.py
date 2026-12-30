"""SportsDataverse (hoopR) season files, published as GitHub release assets.

Licence: CC BY 4.0. Credit "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0".
Docs: https://github.com/sportsdataverse/hoopR-mbb-data
"""

from __future__ import annotations

import pandas as pd

from pipeline.config import current_season
from pipeline.sources.base import Source

BASE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
DATASETS = {
    "schedule": "espn_mens_college_basketball_schedules/mbb_schedule_{season}.parquet",
    "team_box": "espn_mens_college_basketball_team_boxscores/team_box_{season}.parquet",
    "player_box": "espn_mens_college_basketball_player_boxscores/player_box_{season}.parquet",
    "shots": "espn_mens_college_basketball_shots/shots_{season}.parquet",
    "crosswalk": "mbb_crosswalk/mbb_team_crosswalk_{season}.parquet",
}


def _is_parquet(body: bytes) -> None:
    if not (body.startswith(b"PAR1") and body.endswith(b"PAR1")):
        raise ValueError("not a complete parquet file")


class HoopR(Source):
    name = "hoopr"
    min_interval = 0.5

    def load(self, dataset: str, season: int, max_age_hours: float = 3,
             columns: list[str] | None = None) -> pd.DataFrame:
        fetched = self.download(
            f"{BASE}/{DATASETS[dataset].format(season=season)}",
            f"{dataset}_{season}.parquet",
            max_age_hours=max_age_hours if season >= current_season() else None,
            validate=_is_parquet,
        )
        return pd.read_parquet(fetched.path, columns=columns)
