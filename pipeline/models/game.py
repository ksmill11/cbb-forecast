"""The game model: expected margin and total, then one simulated score distribution.

Margin and total are each predicted by a regularised regression and by LightGBM. The blend and
the feature groups are chosen on validation seasons only. Win chance, projected score, margin and
total all come from the same simulated games, so they can never contradict each other.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, RidgeCV

GROUPS: dict[str, list[str]] = {
    "ratings": ["base_margin", "base_total", "pace", "home_court", "games_min"],
    "elo": ["elo_diff"],
    "torvik": ["torvik_margin", "torvik_total"],
    "four_factors": ["efg_diff", "efg_sum", "tov_diff", "tov_sum", "orb_diff", "orb_sum",
                     "ftr_diff", "ftr_sum"],
    "matchups": ["match_three", "match_three_skill", "match_boards", "match_turnovers",
                 "match_rim", "match_rim_defense", "pace_clash", "fg3r_sum", "rim_diff"],
    "form": ["form_diff", "form_sum"],
    "luck": ["luck_diff"],
    "schedule": ["rest_diff", "week_diff", "week_sum", "miles_diff", "zones_diff", "climb_diff"],
    "home_court": ["home_extra"],
    "absences": ["missing_diff", "missing_sum", "missing_skill_diff", "missing_skill_sum"],
}
TARGETS = ("margin", "total")


class MissingInputs(ValueError):
    """Something the model relies on has no data at all, for example because a site refused us."""


SIMULATIONS = 10_000
TREES = {"objective": "l2", "learning_rate": 0.03, "num_leaves": 12, "min_child_samples": 200,
         "feature_fraction": 0.6, "bagging_fraction": 0.7, "bagging_freq": 1, "lambda_l2": 20.0,
         "verbose": -1, "seed": 7, "deterministic": True, "force_row_wise": True}
ROUNDS = 350


def columns_for(groups: list[str]) -> list[str]:
    return [c for g in groups for c in GROUPS[g]]


def targets(f: pd.DataFrame) -> pd.DataFrame:
    home, away = f["home_score"].astype("float64"), f["away_score"].astype("float64")
    return pd.DataFrame({"margin": home - away, "total": home + away})


@dataclass
class Linear:
    """Ridge regression kept as plain numbers, so it can be saved as readable JSON."""

    columns: list[str]
    centre: list[float] = field(default_factory=list)
    scale: list[float] = field(default_factory=list)
    weights: list[float] = field(default_factory=list)
    intercept: float = 0.0

    def fit(self, f: pd.DataFrame, y: pd.Series, weight: np.ndarray | None = None) -> Linear:
        """`weight` says how much each game counts. Without it, every game counts the same."""
        x = f[self.columns].astype("float64")
        self.centre = x.mean().tolist()
        self.scale = x.std().replace(0, 1).tolist()
        z = ((x.fillna(x.mean()) - self.centre) / self.scale).to_numpy()
        if weight is None:
            model = RidgeCV(alphas=[1, 10, 100, 1000, 5000]).fit(z, y.to_numpy())
        else:
            model = Ridge(alpha=100).fit(z, y.to_numpy(), sample_weight=weight)
        self.weights, self.intercept = model.coef_.tolist(), float(model.intercept_)
        return self

    def contributions(self, f: pd.DataFrame) -> pd.DataFrame:
        """Points each feature adds compared with an average game."""
        z = (f[self.columns].astype("float64") - self.centre) / self.scale
        return z.fillna(0.0) * self.weights

    def predict(self, f: pd.DataFrame) -> np.ndarray:
        return self.contributions(f).sum(axis=1).to_numpy() + self.intercept


@dataclass
class GameModel:
    groups: list[str]
    tree_weight: float = 0.5  # share of the blend given to LightGBM
    linear: dict[str, Linear] = field(default_factory=dict)
    trees: dict[str, lgb.Booster] = field(default_factory=dict)
    spread: dict[str, float] = field(default_factory=dict)  # sizes of typical misses
    version: str = "unsaved"
    trained_through: str = ""

    def fit(self, f: pd.DataFrame) -> GameModel:
        y, columns = targets(f), columns_for(self.groups)
        for t in TARGETS:
            self.linear[t] = Linear(columns).fit(f, y[t])
            if self.tree_weight > 0:
                data = lgb.Dataset(f[columns].astype("float64"), y[t] - self.linear[t].predict(f))
                self.trees[t] = lgb.train(TREES, data, ROUNDS)
        self.trained_through = str(f["date"].max().date())
        return self

    def check_inputs(self, f: pd.DataFrame) -> None:
        gone = [c for c in columns_for(self.groups) if f[c].isna().all()]
        if gone and len(f):
            raise MissingInputs(f"no data at all for {', '.join(gone)}")

    def predict(self, f: pd.DataFrame, tree_weight: float | None = None) -> pd.DataFrame:
        weight = self.tree_weight if tree_weight is None else tree_weight
        x = f[columns_for(self.groups)].astype("float64")
        out = {}
        for t in TARGETS:
            out[t] = self.linear[t].predict(f)
            if weight > 0:  # trees learn what the regression misses
                out[t] = out[t] + weight * self.trees[t].predict(x)
        return pd.DataFrame(out, index=f.index)

    def calibrate(self, predicted: pd.DataFrame, f: pd.DataFrame) -> GameModel:
        """Learn the size of typical misses from games the model was NOT trained on."""
        self.spread = fit_spread(predicted, targets(f), f["games_min"])
        return self

    # Saving ----------------------------------------------------------------
    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "model.json").write_text(json.dumps({
            "version": self.version, "trained_through": self.trained_through,
            "groups": self.groups, "tree_weight": self.tree_weight, "spread": self.spread,
            "linear": {t: vars(m) for t, m in self.linear.items()},
        }, indent=1))
        for t, booster in self.trees.items():
            (folder / f"trees_{t}.txt").write_text(booster.model_to_string())

    @classmethod
    def load(cls, folder: Path) -> GameModel:
        saved = json.loads((folder / "model.json").read_text())
        model = cls(saved["groups"], saved["tree_weight"], spread=saved["spread"],
                    version=saved["version"], trained_through=saved["trained_through"])
        model.linear = {t: Linear(**v) for t, v in saved["linear"].items()}
        if model.tree_weight > 0:
            model.trees = {t: lgb.Booster(model_str=(folder / f"trees_{t}.txt").read_text())
                           for t in TARGETS}
        return model


# The score distribution ------------------------------------------------------
def _features_of_spread(predicted: pd.DataFrame, games_min: pd.Series) -> np.ndarray:
    return np.column_stack([
        np.ones(len(predicted)),
        (predicted["total"].to_numpy() - 142) / 20,  # more points, more variation
        np.exp(-games_min.to_numpy(dtype=float) / 5),  # less is known early in a season
    ])


def fit_spread(predicted: pd.DataFrame, actual: pd.DataFrame, games_min: pd.Series
               ) -> dict[str, float]:
    """Fit log(sd) = a + b*total + c*early by maximum likelihood, for margin and total."""
    from scipy.optimize import minimize

    x, out = _features_of_spread(predicted, games_min), {}
    for t in TARGETS:
        miss = (actual[t] - predicted[t]).to_numpy()

        def loss(p: np.ndarray, miss: np.ndarray = miss) -> float:
            log_sd = x @ p
            return float(np.mean(log_sd + 0.5 * (miss / np.exp(log_sd)) ** 2))

        best = minimize(loss, [np.log(miss.std()), 0.0, 0.0], method="Nelder-Mead").x
        out |= {f"{t}_{k}": float(v) for k, v in zip(("base", "total", "early"), best,
                                                     strict=True)}
    return out


def spreads(predicted: pd.DataFrame, games_min: pd.Series, spread: dict[str, float]
            ) -> pd.DataFrame:
    x = _features_of_spread(predicted, games_min)
    return pd.DataFrame({t: np.exp(x @ [spread[f"{t}_{k}"] for k in ("base", "total", "early")])
                         for t in TARGETS}, index=predicted.index)


def simulate(margin: float, total: float, sd_margin: float, sd_total: float, seed: int,
             n: int = SIMULATIONS) -> tuple[np.ndarray, np.ndarray]:
    """Play one game `n` times. Returns whole-number home and away scores, never tied.

    Draws come in mirrored pairs, so a game seen from the other side gives the mirrored answer
    and the averages match the inputs closely.
    """
    rng = np.random.default_rng(seed)
    half = rng.standard_normal((2, n // 2))
    z = np.concatenate([half, -half], axis=1)
    m, t = margin + sd_margin * z[0], total + sd_total * z[1]
    home, away = np.rint((t + m) / 2), np.rint((t - m) / 2)
    home, away = np.maximum(home, 20), np.maximum(away, 20)
    # A tie after rounding is settled by whichever side was ahead before rounding.
    tied = home == away
    home[tied & (m >= 0)] += 1
    away[tied & (m < 0)] += 1
    return home.astype(int), away.astype(int)


def summarise(home: np.ndarray, away: np.ndarray) -> dict[str, float]:
    margin, total = home - away, home + away
    return {
        "home_score": float(home.mean()), "away_score": float(away.mean()),
        "margin": float(margin.mean()), "total": float(total.mean()),
        "home_win": float((margin > 0).mean()),
        "margin_low": float(np.quantile(margin, 0.1)),
        "margin_high": float(np.quantile(margin, 0.9)),
        "total_low": float(np.quantile(total, 0.1)),
        "total_high": float(np.quantile(total, 0.9)),
    }


def forecast(model: GameModel, f: pd.DataFrame, n: int = SIMULATIONS) -> pd.DataFrame:
    """Full forecast for each game, all from its simulated scores."""
    predicted = model.predict(f)
    sd = spreads(predicted, f["games_min"], model.spread)
    rows = [summarise(*simulate(p.margin, p.total, s.margin, s.total, int(game), n))
            for game, p, s in zip(f["game_id"], predicted.itertuples(), sd.itertuples(),
                                  strict=True)]
    out = pd.DataFrame(rows, index=f.index)
    out.insert(0, "game_id", f["game_id"])
    return out.assign(sd_margin=sd["margin"], sd_total=sd["total"])
