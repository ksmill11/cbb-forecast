"""Replay past seasons against the betting lines: docs/betting.md.

For each season the model, and the chance to cover, are learned from earlier seasons only. Every
bet risks 1 unit at -110, so a win pays 0.91 units. This is a backtest, not live results.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.evaluate import backtest as bt
from pipeline.evaluate.report import CHOSEN, TREE_WEIGHT
from pipeline.export import site
from pipeline.models import cover
from pipeline.quality import _markdown

WIN = 100 / 110
MARKETS = [("Spread", "last recorded line", "spread"), ("Spread", "opening line", "spread_open"),
           ("Total", "last recorded line", "total"), ("Total", "opening line", "total_open")]


def replay(p: pd.DataFrame, f: pd.DataFrame, lines: pd.DataFrame) -> pd.DataFrame:
    """One row per game and market: our chance to cover and how the bet ended."""
    columns = ["spread", "total", "spread_open", "total_open"]
    middle = lines[["game_id", *columns]].astype(dict.fromkeys(columns, "float64"))
    middle = middle.groupby("game_id").median()
    out = []
    for market, when, column in MARKETS:
        kind = "margin" if market == "Spread" else "total"
        sign = -1 if market == "Spread" else 1

        def as_line(name: str, sign: int = sign) -> pd.Series:
            return sign * f["game_id"].map(middle[name])

        line, last = as_line(column), as_line("spread" if market == "Spread" else "total")
        d = pd.DataFrame({"season": p["season"], "margin": p[kind], "sd_margin": p[f"sd_{kind}"],
                          "actual_margin": p[f"actual_{kind}"]})
        for season in range(cover.FIRST_SEASON + 1, int(d["season"].max()) + 1):
            # Always learned from last recorded lines: opening lines only exist recently.
            slope = cover.fit(d[d["season"] < season], last)
            now = d[(d["season"] == season) & line.reindex(d.index).notna()]
            if market == "Spread" and len(now):
                now = now[[not cover.looks_backwards(m, k) for m, k in
                           zip(now["margin"], line[now.index], strict=True)]]
            gap, result = now["margin"] - line[now.index], now["actual_margin"] - line[now.index]
            out.append(pd.DataFrame({
                "season": season, "market": market, "line": when, "date": f.loc[now.index, "date"],
                "gap": gap, "chance": [cover.chance(g, s, slope) for g, s in
                                       zip(gap, now["sd_margin"], strict=True)],
                "won": np.where((result == 0) | (gap == 0), np.nan,
                                np.sign(result) == np.sign(gap))}))
    return pd.concat(out)


def record(d: pd.DataFrame) -> dict:
    won = d["won"].dropna()
    n, wins = len(won), int(won.sum())
    if not n:
        return {"bets": 0}
    profit = wins * WIN - (n - wins)
    return {"bets": n, "record": f"{wins}-{n - wins}", "won %": round(100 * wins / n, 1),
            "give or take": round(196 * np.sqrt(0.25 / n), 1), "units": round(profit, 1),
            "return %": round(100 * profit / n, 1)}


def table(d: pd.DataFrame, by: list[str]) -> str:
    rows = {" / ".join(map(str, k)): record(g) for k, g in d.groupby(by, observed=True)}
    return _markdown(pd.DataFrame(rows).T.rename_axis(" / ".join(by)))


def run(features: pd.DataFrame, lines: pd.DataFrame) -> str:
    last = int(features.loc[features["status"] == "final", "season"].max())
    f = bt.finished(features, last)
    sets = {"model": CHOSEN, "no torvik": [g for g in CHOSEN if g != "torvik"]}
    p = bt.walk_forward(f, sets, list(range(bt.WARM_UP, last + 1)), (TREE_WEIGHT,))
    replays = {n: replay(bt.add_probability(q.drop(columns="config"), f), f, lines)
               for n, q in p.groupby("config")}
    d, safe = replays["model"], replays["no torvik"]
    picks, safe = d[d["chance"] > cover.BREAK_EVEN], safe[safe["chance"] > cover.BREAK_EVEN]
    spreads = d[d["market"] == "Spread"].copy()
    spreads["chance to cover"] = pd.cut(
        spreads["chance"], [0.5, 0.51, cover.BREAK_EVEN, 0.54, 0.56, 1],
        labels=["50-51%", "51-52.4%", "52.4-54%", "54-56%", "56%+"])
    site.save("backtest", site.backtest_file(d))
    text = "\n".join([
        "# Against the betting lines", "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC, games through "
        f"{f['date'].max():%Y-%m-%d}. **A backtest, not live results.** Every bet risks 1 unit at "
        "-110, where 52.4% must win to break even. Seasons are named by the year they end.", "",
        "- We cannot confirm these prices could have been bet. Opening lines move quickly.",
        "- Neutral-site spreads are left out in 2023 and 2026, because the source lists some of "
        "them backwards. Before this was found on 2026-12-30, they made past profits look better.",
        "- Past rosters and Torvik ratings were downloaded later and may carry hindsight. "
        f"{last - 1}-{last % 100:02d} data was downloaded during the season.", "",
        "## The suggestion rule: every side with a chance to cover above break-even", "",
        table(picks, ["market", "line", "season"]), "",
        "## Same rule, without Torvik", "", table(safe, ["market", "line", "season"]), "",
        "## Spreads: did a higher estimated chance win more?", "",
        table(spreads, ["line", "chance to cover"]), "",
        f"Only {last - 1}-{last % 100:02d}:", "",
        table(spreads[spreads["season"] == last], ["line", "chance to cover"]), ""])
    (config.ROOT / "docs" / "betting.md").write_text(text)
    return text
