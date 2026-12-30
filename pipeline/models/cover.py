"""Chance that our side of the spread covers, learned from how past disagreements turned out.

The raw simulation is overconfident here, because the line usually knows things we do not. So the
gap between forecast and line is scaled by one number, learned from walk-forward forecasts. This
runs after the forecast is finished; the line never changes the forecast itself.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

FIRST_SEASON = 2023  # first season with lines from named sportsbooks
BREAK_EVEN = 110 / 210  # share of bets that must win at the usual price of -110
FILE = "cover.json"


def looks_backwards(margin: float, line: float) -> bool:
    """Forecast and line clearly favour different teams, so the line was probably saved reversed.

    At home sites this practically never happens with a correct line.
    """
    return margin * line < 0 and abs(margin) > 5 and abs(line) > 3


def chance(gap: float, sd_margin: float, slope: float) -> float:
    """From 0.5 for no gap, rising with the gap relative to how unpredictable the game is."""
    return float(1 / (1 + np.exp(-slope * abs(gap) / sd_margin)))


# How fast the chance moves with the points needed. Learned from 16,456 walk-forward forecasts,
# 2022-23 to 2024-25, at eleven spreads each from 15 below the line to 15 above it.
SPREAD_OF_RESULTS = 1.73


def odds(margin: float, line: float, sd_margin: float, slope: float) -> dict:
    """Chance the home side wins by more than k, at any k: 1 / (1 + exp((k - middle) / width)).

    At the line itself this equals `chance` above.
    """
    return {"middle": round(line + slope / SPREAD_OF_RESULTS * (margin - line), 3),
            "width": round(sd_margin / SPREAD_OF_RESULTS, 3)}


def fit(p: pd.DataFrame, line_margin: pd.Series) -> float:
    """`p` holds walk-forward forecasts: margin, sd_margin, season and actual_margin."""
    gap = p["margin"] - line_margin.reindex(p.index)
    result = p["actual_margin"] - line_margin.reindex(p.index)
    keep = (p["season"] >= FIRST_SEASON) & gap.notna() & (gap != 0) & (result != 0)
    size = (gap.abs() / p["sd_margin"])[keep].to_numpy()
    sign = np.where(np.sign(gap[keep]) == np.sign(result[keep]), 1, -1)
    found = minimize_scalar(lambda s: np.logaddexp(0, -s * size * sign).sum(),
                            bounds=(0, 5), method="bounded")
    return round(float(found.x), 4)


def save(slope: float, folder: Path) -> None:
    (folder / FILE).write_text(json.dumps({"slope": slope, "first_season": FIRST_SEASON}) + "\n")


def load(folder: Path) -> float:
    return json.loads((folder / FILE).read_text())["slope"]
