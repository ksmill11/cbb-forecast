"""Backtest report: docs/backtest.md, and docs/final-test.json for the one-time test."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd
from scipy.stats import norm

from pipeline import config
from pipeline.evaluate import backtest as bt
from pipeline.evaluate.metrics import calibration, score
from pipeline.quality import _markdown

# Chosen on 2018-19 to 2023-24 (see the ablation table) and fixed before opening the final test.
CHOSEN = ["ratings", "torvik", "four_factors", "form", "luck", "schedule", "home_court",
          "absences"]
TREE_WEIGHT = 0.0  # LightGBM did not improve the blend by a meaningful amount
FINAL_TEST = config.ROOT / "docs" / "final-test.json"
LINE = "Closing line"


def line_margin(lines: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    middle = lines.groupby("game_id")[["spread", "total"]].median().astype("float64")
    return pd.DataFrame({"margin": -f["game_id"].map(middle["spread"]),
                         "total": f["game_id"].map(middle["total"])}, index=f.index)


def season_results(f: pd.DataFrame, lines: pd.DataFrame, season: int) -> dict[str, pd.DataFrame]:
    """Every method's forecasts for one season, each trained on earlier seasons only."""
    seasons = list(range(bt.WARM_UP, season + 1))
    p = bt.walk_forward(f, {"The model": CHOSEN,
                            "The model without Torvik": [g for g in CHOSEN if g != "torvik"]},
                        seasons, (TREE_WEIGHT,))
    out = dict(bt.baselines(f, [season]).items())
    for name in ("The model without Torvik", "The model"):
        scored = bt.add_probability(p[p["config"] == name].drop(columns="config"), f)
        out[name] = bt.simulated(scored[scored["season"] == season])
    line, y = line_margin(lines, f), bt.targets(f)
    past = f["season"].between(bt.WARM_UP, season - 1) & line["margin"].notna()
    sd = (y["margin"] - line["margin"])[past].std()
    now = (f["season"] == season) & line.notna().all(axis=1)  # both a spread and a total
    out[LINE] = line[now].assign(home_win=norm.cdf(line.loc[now, "margin"] / sd), season=season,
                                 actual_margin=y["margin"], actual_total=y["total"])
    return out


def compare(results: dict[str, pd.DataFrame], index: pd.Index | None = None) -> pd.DataFrame:
    rows = {n: score(p if index is None else p.loc[index.intersection(p.index)])
            for n, p in results.items()}
    return pd.DataFrame(rows).T.rename_axis("method").astype({"games": int}).round(4)


def breakdowns(p: pd.DataFrame, f: pd.DataFrame, teams: pd.DataFrame, line: pd.Series
               ) -> dict[str, pd.DataFrame]:
    d = p.join(f[["date", "home_id"]])
    conference = teams.set_index(["season", "team_id"])["conference"]
    d["conference"] = conference.reindex(
        pd.MultiIndex.from_arrays([d["season"], d["home_id"]])).to_numpy()
    d["month"] = d["date"].dt.strftime("%Y-%m")
    d["favourite by"] = pd.cut(d["margin"].abs(), [0, 3, 7, 12, 20, 100],
                               labels=["0-3", "3-7", "7-12", "12-20", "20+"], right=False)
    d["model_error"] = (d["margin"] - d["actual_margin"]).abs()
    d["line_error"] = (line.reindex(d.index) - d["actual_margin"]).abs()
    d["model_same_games"] = d["model_error"].where(d["line_error"].notna())
    d["picked_%"] = 100.0 * ((d["home_win"] > 0.5) == (d["actual_margin"] > 0))
    out = {}
    for column in ("month", "favourite by", "conference"):
        out[column] = d.groupby(column, observed=True).agg(
            games=("margin", "size"), picked_winner=("picked_%", "mean"),
            model_error=("model_error", "mean"), model_same_games=("model_same_games", "mean"),
            line_error=("line_error", "mean")).round(2)
    return out


def run(features: pd.DataFrame, tables: dict[str, pd.DataFrame], open_test: bool) -> str:
    lines = tables["lines"]
    if open_test and FINAL_TEST.exists():
        raise SystemExit(f"{FINAL_TEST.name} already exists: the final test is only run once.")
    f = bt.finished(features, bt.VALIDATE)
    parts = ["# Backtest report", "",
             f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. Division I games only. Every "
             "season is predicted by a model trained only on earlier seasons, using only what was "
             "known before each game's date. **These are backtests, not live results.**", ""]
    parts += _section("Validation: 2024-25", f, lines, bt.VALIDATE)

    if open_test:
        g = bt.finished(features, bt.TEST)
        results = season_results(g, lines, bt.TEST)
        same = results[LINE].index
        FINAL_TEST.write_text(json.dumps({
            "opened": datetime.now(UTC).isoformat(timespec="seconds"),
            "season": bt.TEST, "groups": CHOSEN, "tree_weight": TREE_WEIGHT,
            "all_games": compare({k: v for k, v in results.items() if k != LINE}
                                 ).to_dict("index"),
            "games_with_a_line": compare(results, same).to_dict("index"),
            "calibration": calibration(
                results["The model"]["home_win"].to_numpy(),
                (results["The model"]["actual_margin"] > 0).to_numpy()).to_dict("index"),
            "breakdowns": {k: v.to_dict("index") for k, v in breakdowns(
                results["The model"], g, tables["team_seasons"],
                results[LINE]["margin"]).items()},
        }, indent=1))
    if FINAL_TEST.exists():
        parts += _final_section(json.loads(FINAL_TEST.read_text()))

    table = bt.ablation(f, bt.ALL_GROUPS, bt.CHOOSE).round(4)
    parts += ["## What each feature group adds (2018-19 to 2023-24)",
              "How much worse the forecasts get without each group. A z above about 2 is unlikely "
              "to be luck. Groups that did not help (`elo`, `matchups`) were dropped.", "",
              _markdown(table), ""]
    text = "\n".join(parts)
    (config.ROOT / "docs" / "backtest.md").write_text(text)
    return text


NOTES = [
    "", "- Betting lines are the last ones recorded by CollegeBasketballData. We cannot confirm "
    "they are true closing prices. Before 2022-23 none are from a named sportsbook.",
    "- Rosters and Torvik ratings were downloaded after these seasons ended, so they could carry "
    "some hindsight. The version without Torvik is shown for that reason. Live results settle it.",
    ""]


def _section(title: str, f: pd.DataFrame, lines: pd.DataFrame, season: int) -> list[str]:
    results = season_results(f, lines, season)
    model = results["The model"]
    table = calibration(model["home_win"].to_numpy(), (model["actual_margin"] > 0).to_numpy())
    return [f"## {title}", "All games:", "",
            _markdown(compare({k: v for k, v in results.items() if k != LINE})), "",
            "Only games that also have a betting line:", "",
            _markdown(compare(results, results[LINE].index)), *NOTES,
            "When the model gave a team this chance, how often did it win?", "",
            _markdown(table.round(3)), ""]


def _final_section(saved: dict) -> list[str]:
    def frame(rows: dict, name: str) -> str:
        return _markdown(pd.DataFrame(rows).T.rename_axis(name).pipe(_whole_games))

    out = ["## Final test: 2025-26 (opened once)",
           f"All choices were fixed before this season was opened on {saved['opened'][:10]}. "
           "All games:", "", frame(saved["all_games"], "method"), "",
           "Only games that also have a betting line:", "",
           frame(saved["games_with_a_line"], "method"), "", *(
               ["**Corrected on 2026-12-30.** The source lists some neutral-site spreads backwards "
                "this season, which made the line look worse than it was. Without neutral-site "
                "games:", "", frame(saved["games_with_a_checked_line"], "method")]
               if "games_with_a_checked_line" in saved else []), *NOTES,
           "When the model gave a team this chance, how often did it win?", "",
           _markdown(pd.DataFrame(saved["calibration"]).T.rename_axis("chance")
                     .pipe(_whole_games).round(3)), ""]
    for name, rows in saved["breakdowns"].items():
        out += [f"By {name}{' (home team)' if name == 'conference' else ''}:", "",
                frame(rows, name), ""]
    return out


def _whole_games(table: pd.DataFrame) -> pd.DataFrame:
    return table.astype({"games": int})

