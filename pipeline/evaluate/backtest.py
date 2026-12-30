"""Walk-forward backtest: every season is predicted by a model trained only on earlier ones."""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.stats import norm

from pipeline.evaluate.metrics import log_loss
from pipeline.models.game import (
    GROUPS,
    TREES,
    GameModel,
    fit_spread,
    simulate,
    spreads,
    summarise,
    targets,
)

FIRST_TRAINING = 2016
WARM_UP = 2018  # first season predicted; used only to learn the size of misses
CHOOSE = [2019, 2020, 2021, 2022, 2023, 2024]  # for choosing features and the blend
VALIDATE = 2025  # must confirm the choice
TEST = 2026  # opened once, at the end

_FEATURES: pd.DataFrame | None = None


def _load(frame: pd.DataFrame) -> None:
    global _FEATURES
    _FEATURES = frame
    TREES["num_threads"] = 1


def _one(job: tuple[int, tuple[str, ...], tuple[float, ...]]) -> pd.DataFrame:
    season, groups, weights = job
    f = _FEATURES
    train = f[(f["season"] < season) & (f["season"] >= FIRST_TRAINING)]
    test = f[f["season"] == season]
    model = GameModel(list(groups), tree_weight=max(weights)).fit(train)
    out = []
    for w in weights:
        p = model.predict(test, w)
        out.append(p.assign(game_id=test["game_id"], season=season, weight=w))
    return pd.concat(out)


def walk_forward(f: pd.DataFrame, configs: dict[str, list[str]], seasons: list[int],
                 weights: tuple[float, ...] = (0.5,)) -> pd.DataFrame:
    """Predict each season for each named set of feature groups."""
    jobs = [(s, tuple(groups), weights) for groups in configs.values() for s in seasons]
    names = [name for name in configs for _ in seasons]
    with ProcessPoolExecutor(os.cpu_count(), initializer=_load, initargs=(f,)) as pool:
        parts = list(pool.map(_one, jobs))
    return pd.concat([p.assign(config=n) for n, p in zip(names, parts, strict=True)])


def add_probability(p: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    """Win chance for each season, with typical misses learned from earlier seasons only."""
    actual = targets(f)
    out = []
    for season in sorted(p["season"].unique())[1:]:
        before, now = p[p["season"] < season], p[p["season"] == season].copy()
        spread = fit_spread(before, actual.loc[before.index], f.loc[before.index, "games_min"])
        sd = spreads(now, f.loc[now.index, "games_min"], spread)
        now["home_win"] = norm.cdf(now["margin"] / sd["margin"])
        now["sd_margin"], now["sd_total"] = sd["margin"], sd["total"]
        out.append(now)
    out = pd.concat(out)
    out["actual_margin"], out["actual_total"] = actual["margin"], actual["total"]
    return out


def simulated(p: pd.DataFrame) -> pd.DataFrame:
    """Replace each forecast with the summary of its 10,000 simulated games, as published."""
    rows = [summarise(*simulate(r.margin, r.total, r.sd_margin, r.sd_total, int(r.game_id)))
            for r in p.itertuples()]
    out = pd.DataFrame(rows, index=p.index)
    return p.drop(columns=[c for c in out if c in p]).join(out)


def baselines(f: pd.DataFrame, seasons: list[int]) -> dict[str, pd.DataFrame]:
    """Simple methods the model has to beat, each tuned on earlier seasons only."""
    y = targets(f)
    out: dict[str, list[pd.DataFrame]] = {"Home team wins": [], "Elo": [], "My ratings only": []}
    for season in seasons:
        past = f[(f["season"] < season) & (f["season"] >= FIRST_TRAINING)]
        now = f[f["season"] == season]
        real = {"actual_margin": y.loc[now.index, "margin"],
                "actual_total": y.loc[now.index, "total"], "season": season}
        home = past["home_court"] == 1
        rate = (y.loc[past.index[home], "margin"] > 0).mean()
        edge = y.loc[past.index[home], "margin"].mean()
        typical = y.loc[past.index, "total"].mean()
        at_home = now["home_court"] == 1
        out["Home team wins"].append(pd.DataFrame({
            "home_win": np.where(at_home, rate, 0.5), "margin": np.where(at_home, edge, 0.0),
            "total": typical, **real}, index=now.index))
        points = np.polyfit(past["elo_diff"], y.loc[past.index, "margin"], 1)[0]
        out["Elo"].append(pd.DataFrame({
            "home_win": now["elo_prob"], "margin": points * now["elo_diff"],
            "total": np.nan, **real}, index=now.index))
        sd = (y.loc[past.index, "margin"] - past["base_margin"]).std()
        out["My ratings only"].append(pd.DataFrame({
            "home_win": norm.cdf(now["base_margin"] / sd), "margin": now["base_margin"],
            "total": now["base_total"], **real}, index=now.index))
    return {k: pd.concat(v) for k, v in out.items()}


def ablation(f: pd.DataFrame, groups: list[str], seasons: list[int]) -> pd.DataFrame:
    """Remove one feature group at a time. Positive numbers mean the group was helping."""
    configs = {"all": groups} | {f"without {g}": [x for x in groups if x != g]
                                 for g in groups if g != "ratings"}
    p = walk_forward(f, configs, [min(seasons) - 1, *seasons])
    scored = {name: add_probability(q.drop(columns="config"), f)
              for name, q in p.groupby("config")}
    full, rows = scored["all"], []
    for g in groups[1:]:
        less = scored[f"without {g}"].loc[full.index]
        margin = ((less["margin"] - less["actual_margin"]) ** 2
                  - (full["margin"] - full["actual_margin"]) ** 2)
        total = ((less["total"] - less["actual_total"]) ** 2
                 - (full["total"] - full["actual_total"]) ** 2)
        won = (full["actual_margin"] > 0).to_numpy()
        rows.append({
            "group": g,
            "margin_gain": (less["margin"] - less["actual_margin"]).abs().mean()
            - (full["margin"] - full["actual_margin"]).abs().mean(),
            "margin_z": margin.mean() / (margin.std() / np.sqrt(len(margin))),
            "total_gain": (less["total"] - less["actual_total"]).abs().mean()
            - (full["total"] - full["actual_total"]).abs().mean(),
            "total_z": total.mean() / (total.std() / np.sqrt(len(total))),
            "log_loss_gain": log_loss(less["home_win"].to_numpy(), won)
            - log_loss(full["home_win"].to_numpy(), won),
        })
    return pd.DataFrame(rows).set_index("group")


def finished(features: pd.DataFrame, through: int) -> pd.DataFrame:
    keep = (features["status"] == "final") & features["season"].between(FIRST_TRAINING, through)
    return features[keep].reset_index(drop=True)


ALL_GROUPS = list(GROUPS)
