"""Player stat lines, built up in steps: chance to play, minutes, use of the ball, efficiency,
then pace and opponent. Every step is a small regression saved as plain JSON.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import nbinom
from sklearn.linear_model import LogisticRegression, Ridge

from pipeline.features.players import RATES

STATS = ["pts", "reb", "ast", "fg3m", "stl", "blk", "tov"]
SHOWN = ["min", "pts", "reb", "ast", "fg3m"]
# How many minutes of the average player to mix into each rate. Chosen on 2021-22 to 2023-24.
SHRINK = {"shots": 12.0, "eff": 120.0, "reb": 25.0, "ast": 20.0, "fg3m": 15.0, "stl": 120.0,
          "blk": 40.0, "tov": 80.0}
OLD_WEIGHT = 0.2  # what a minute played last season is worth next to a recent one
TEAM_MINUTES = 200.0
MOST_MINUTES = 38.5


def _play_inputs(r: pd.DataFrame) -> np.ndarray:
    return np.column_stack([
        r["recent"], r["missed"] == 0, r["missed"].clip(upper=6), r["missed"] >= 6,
        r["n"] / r["team_n"], np.minimum(r["ew_min"], 30) / 10, r["start"]])


def _minute_inputs(r: pd.DataFrame) -> np.ndarray:
    n = r["n"].to_numpy()
    before = (r["old_min"] / r["old_n"].clip(lower=1)).to_numpy()
    known = (r["old_n"] >= 5).to_numpy() * 1.0
    early = np.exp(-n / 5)
    return np.column_stack([
        r["ew_min"], r["fast_min"], r["last_min"], r["avg_min"], r["start"] * 10,
        early * 10, early * r["ew_min"], early * known * 10, early * known * before,
        r["missed"].clip(upper=5), r["recent"] * 10, r["vacant"] / 10,
        r["vacant"] / 100 * r["ew_min"], r["gap"].abs() / 10,
        r["gap"].abs() / 100 * r["ew_min"], np.maximum(r["ew_min"] - 25, 0)])


def add_context(rows: pd.DataFrame, features: pd.DataFrame) -> pd.DataFrame:
    """Join the game-level expectations and the minutes left behind by absent teammates."""
    g = features[["game_id", "home_id", "base_margin", "base_total", "pace"]]
    r = rows.merge(g, on="game_id", how="inner")
    home = np.where(r["team_id"] == r["home_id"], 1.0, -1.0)
    r["gap"] = home * r["base_margin"]
    r["team_points"] = (r["base_total"] + r["gap"]) / 2
    gone = r["ew_min"] * r["n"] / r["team_n"] * (r["missed"] > 0)
    r["vacant"] = gone.groupby([r["game_id"], r["team_id"]]).transform("sum") - gone
    return r.drop(columns=["home_id", "base_margin", "base_total"])


def _rates(r: pd.DataFrame, typical: dict[str, float]) -> dict[str, np.ndarray]:
    """Per-minute rates: recent games, then last season, then the average player."""
    recent, old = r["ew_total"].to_numpy(), OLD_WEIGHT * r["old_min"].clip(upper=600).to_numpy()
    scale = (OLD_WEIGHT * r["old_min"].clip(upper=600) / r["old_min"].clip(lower=1)).to_numpy()
    out = {}
    for s in ("shots", "reb", "ast", "fg3m", "stl", "blk", "tov"):
        k = SHRINK[s]
        out[s] = ((r[f"ew_{s}"] + scale * r[f"old_{s}"] + k * typical[s])
                  / (recent + old + k)).to_numpy()
    k = SHRINK["eff"] * typical["shots"]
    points = r["ew_pts"] + scale * r["old_pts"] + k * typical["eff"]
    shots = r["ew_shots"] + scale * r["old_shots"] + k
    out["pts"] = out["shots"] * (points / shots).to_numpy()
    return out


def _matchup(stat: str, base: np.ndarray, r: pd.DataFrame) -> np.ndarray:
    """The simple estimate, and how it moves with pace, opponent and missing teammates."""
    own, allowed = r[f"rel_{stat}"], r[f"rel_{stat}_against"]
    return np.column_stack([
        base, base * np.log(r["team_points"] / 70 / r["rel_pts"]), base * np.log(allowed),
        base * np.log(own), base * np.log(r["pace"] / 68), base * r["vacant"] / 100,
        base * r["gap"].abs() / 20])


def _steadiness(a: list[float], mean: np.ndarray) -> np.ndarray:
    """Players with big projections are steadier, relative to the projection, than small ones."""
    return np.exp(np.clip(a[0] + a[1] * np.log(mean), -5, 7))


def _narrowest(size: np.ndarray, chance: np.ndarray, hold: float = 0.8
               ) -> tuple[np.ndarray, np.ndarray]:
    """The shortest run of whole numbers holding at least 80% of the results."""
    top = int(nbinom.ppf(0.98, size, chance).max()) + 1 if len(chance) else 1
    below = np.column_stack([np.zeros(len(chance)),
                             nbinom.cdf(np.arange(top + 1)[None, :], size[:, None],
                                        chance[:, None])])
    low, high = np.zeros(len(chance)), np.full(len(chance), float(top))
    for start in range(top):
        enough = below[:, start + 1:] - below[:, [start]] >= hold
        end = np.where(enough.any(axis=1), start + enough.argmax(axis=1), np.inf)
        better = end - start < high - low
        low, high = np.where(better, start, low), np.where(better, end, high)
    return low, high


@dataclass
class PlayerModel:
    version: str = "unsaved"
    trained_through: str = ""
    typical: dict[str, float] = field(default_factory=dict)
    play: list[float] = field(default_factory=list)
    minutes: list[float] = field(default_factory=list)
    stats: dict[str, list[float]] = field(default_factory=dict)
    noise: dict[str, list[float]] = field(default_factory=dict)

    def fit(self, r: pd.DataFrame) -> PlayerModel:
        on = r[r["actual_min"] > 0]
        total = on["actual_min"].sum()
        self.typical = {s: float(on[f"actual_{s}"].sum() / total) for s in RATES}
        self.typical["eff"] = self.typical["pts"] / self.typical["shots"]
        m = LogisticRegression(max_iter=500).fit(_play_inputs(r), r["actual_min"] > 0)
        self.play = [float(m.intercept_[0]), *map(float, m.coef_[0])]
        m = Ridge(1.0).fit(_minute_inputs(on), on["actual_min"])
        self.minutes = [float(m.intercept_), *map(float, m.coef_)]
        minutes = self.expected_minutes(r)["min"].to_numpy()
        keep = (r["actual_min"] > 0).to_numpy()
        rates = _rates(r, self.typical)
        for s in STATS:
            x = _matchup(s, minutes * rates[s], r)[keep]
            m = Ridge(1.0, fit_intercept=False).fit(x, r[f"actual_{s}"][keep])
            self.stats[s] = list(map(float, m.coef_))
        self.trained_through = f"{r['date'].max():%Y-%m-%d}"
        return self

    def expected_minutes(self, r: pd.DataFrame) -> pd.DataFrame:
        """Minutes if the player plays. Weighted by the chance to play, each team adds to 200."""
        z = self.play[0] + _play_inputs(r).astype(float) @ np.array(self.play[1:])
        chance = 1 / (1 + np.exp(-z))
        if "force" in r:  # manual overrides: 0 is out, 1 is available
            chance = np.where(r["force"].notna(), r["force"], chance)
        raw = np.clip(self.minutes[0] + _minute_inputs(r) @ np.array(self.minutes[1:]), 1, None)
        out = pd.DataFrame({"play": chance, "min": np.minimum(raw, MOST_MINUTES)}, index=r.index)
        team = [r["game_id"], r["team_id"]]
        for _ in range(4):  # repeat because nobody may pass the most minutes
            total = (out["play"] * out["min"]).groupby(team).transform("sum")
            # With only a few known players we cannot account for all 200 minutes.
            share = np.clip(TEAM_MINUTES / total.clip(lower=1), 0.6, 1.4)
            out["min"] = np.minimum(out["min"] * share, MOST_MINUTES)
        return out

    def predict(self, r: pd.DataFrame) -> pd.DataFrame:
        """Average stat line if the player plays."""
        out = self.expected_minutes(r)
        rates = _rates(r, self.typical)
        for s in STATS:
            x = _matchup(s, out["min"].to_numpy() * rates[s], r)
            out[s] = np.clip(x @ np.array(self.stats[s]), 0.01, None)
        return out

    def calibrate(self, p: pd.DataFrame, r: pd.DataFrame) -> PlayerModel:
        """Learn typical misses from forecasts of seasons the model had not seen."""
        on = (r["actual_min"] > 0).to_numpy()
        for s in STATS:
            mean, real = p[s].to_numpy()[on], r[f"actual_{s}"].to_numpy()[on]

            def loss(a: np.ndarray, mean=mean, real=real) -> float:
                size = _steadiness(a, mean)
                return -nbinom.logpmf(real, size, size / (size + mean)).mean()

            self.noise[s] = [float(a) for a in minimize(loss, [1.0, 0.5], method="Nelder-Mead",
                                                        options={"xatol": .01, "fatol": 1e-6}).x]
        edges = [0, 8, 14, 20, 26, 31, 40]
        miss = r["actual_min"].to_numpy()[on] - p["min"].to_numpy()[on]
        group = np.digitize(p["min"].to_numpy()[on], edges[1:-1])
        self.noise["min"] = [float(q) for g in range(len(edges) - 1)
                             for q in np.quantile(miss[group == g], [0.1, 0.5, 0.9])]
        return self

    def ranges(self, p: pd.DataFrame) -> pd.DataFrame:
        """Middle result and the range that should hold 8 times in 10."""
        out = pd.DataFrame(index=p.index)
        q = np.array(self.noise["min"]).reshape(-1, 3)
        group = np.digitize(p["min"], [8, 14, 20, 26, 31])
        for j, name in enumerate(("low", "mid", "high")):
            out[f"min_{name}"] = np.clip(p["min"] + q[group, j], 0, 45).round()
        for s in STATS:
            size = _steadiness(self.noise[s], p[s].to_numpy())
            chance = size / (size + p[s].to_numpy())
            out[f"{s}_mid"] = nbinom.ppf(0.5, size, chance)
            out[f"{s}_low"], out[f"{s}_high"] = _narrowest(size, chance)
        return out

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "model.json").write_text(json.dumps(asdict(self), indent=1) + "\n")

    @classmethod
    def load(cls, folder: Path) -> PlayerModel:
        return cls(**json.loads((folder / "model.json").read_text()))
