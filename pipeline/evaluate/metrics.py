"""Scoring rules for game forecasts."""

from __future__ import annotations

import numpy as np
import pandas as pd


def log_loss(p: np.ndarray, won: np.ndarray) -> float:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-np.mean(np.where(won, np.log(p), np.log(1 - p))))


def brier(p: np.ndarray, won: np.ndarray) -> float:
    return float(np.mean((p - won) ** 2))


def score(frame: pd.DataFrame) -> dict[str, float]:
    """`frame` needs home_win, margin, total and the actual_margin / actual_total columns."""
    won = (frame["actual_margin"] > 0).to_numpy()
    p = frame["home_win"].to_numpy()
    out = {"games": len(frame), "log_loss": log_loss(p, won), "brier": brier(p, won),
           "picked_winner_%": round(100 * float(np.mean((p > 0.5) == won)), 2),
           "margin_error": float((frame["margin"] - frame["actual_margin"]).abs().mean())}
    if frame["total"].notna().all():
        out["total_error"] = float((frame["total"] - frame["actual_total"]).abs().mean())
    return out


def calibration(p: np.ndarray, won: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """When the model said 70%, did it happen 70% of the time? From the favourite's side."""
    favourite = np.maximum(p, 1 - p)
    correct = np.where(p >= 0.5, won, ~won)
    edges = np.linspace(0.5, 1.0, bins // 2 + 1)
    group = np.clip(np.digitize(favourite, edges) - 1, 0, bins // 2 - 1)
    table = pd.DataFrame({"group": group, "said": favourite, "happened": correct})
    out = table.groupby("group").agg(games=("said", "size"), said=("said", "mean"),
                                     happened=("happened", "mean"))
    out.index = [f"{edges[i]:.0%} to {edges[i + 1]:.0%}" for i in out.index]
    return out
