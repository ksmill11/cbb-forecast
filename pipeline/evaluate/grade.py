"""Grade live predictions against real results and against the line saved with them."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.export.live import (
    current_lines,
    first_suggestions,
    middle_line,
    official,
    still_suggested,
)
from pipeline.quality import _markdown

BREAK_EVEN = 52.4  # share of bets that must win at the usual price of -110


def graded(log: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Official predictions for finished games, with the result against the saved line."""
    games = tables["games"]
    done = games.loc[games["status"] == "final", ["game_id", "home_score", "away_score"]]
    d = official(log, games).drop(columns=["home_score", "away_score"]).merge(done, on="game_id")
    d["actual_margin"] = (d["home_score"] - d["away_score"]).astype("float64")
    d["actual_total"] = (d["home_score"] + d["away_score"]).astype("float64")
    if "line" not in d:
        d["line"] = None
    d["line_margin"] = [x["margin"] if isinstance(x, dict) else np.nan for x in d["line"]]
    gap = d["margin"] - d["line_margin"]
    result = d["actual_margin"] - d["line_margin"]
    d["covered"] = np.where(gap.isna() | (gap == 0) | (result == 0), np.nan,
                            np.sign(gap) == np.sign(result))
    d["flagged"] = gap.abs().round(1) >= 2
    last = current_lines(tables.get("lines")).reindex(d["game_id"])
    now = [middle_line(*x) for x in zip(d["margin"], last["low"], last["high"], strict=True)]
    moved = pd.Series(now, index=d.index, dtype="float64") - d["line_margin"]
    d["line_moved_our_way"] = np.where(moved.isna() | (moved == 0) | (gap == 0), np.nan,
                                       np.sign(moved) == np.sign(gap))
    return d


def against_the_line(d: pd.DataFrame) -> pd.DataFrame:
    """Share of games in which our side of the line was right. Exact ties with it are left out."""
    rows = {}
    for name, part in (("All games with a line", d), ("2+ points from the line", d[d["flagged"]]),
                       ("Closer than 2 points", d[~d["flagged"]])):
        won, moved = part["covered"].dropna(), part["line_moved_our_way"].dropna()
        n = len(won)
        rows[name] = {
            "games": n, "our side right %": round(100 * won.mean(), 1) if n else np.nan,
            "margin of error": round(196 * np.sqrt(0.25 / n), 1) if n else np.nan,
            "line later moved our way %": round(100 * moved.mean(), 1) if len(moved) else np.nan}
    return pd.DataFrame(rows).T.rename_axis("group")


def suggestion_record(log: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Every suggestion ever made for a finished game, at the line it was made at."""
    made = first_suggestions(log)
    if made.empty:
        return made
    done = games.loc[games["status"] == "final",
                     ["game_id", "tip_utc", "home_score", "away_score"]]
    d = made.drop(columns=["home_score", "away_score", "tip_utc"]).merge(done, on="game_id")
    d = d[d["logged_at"] < d["tip_utc"]]
    side = pd.DataFrame(d["suggestion"].tolist(), index=d.index)
    if d.empty:
        return d
    home = np.where(side["home_side"].astype(bool), 1, -1)
    d["ahead_by"] = home * (d["home_score"] - d["away_score"]).astype("float64") + side["spread"]
    d["result"] = np.select([d["ahead_by"] > 0, d["ahead_by"] < 0], ["win", "loss"], "tie")
    return d


def suggestions_page(log: pd.DataFrame, tables: dict[str, pd.DataFrame],
                     now: datetime | None = None) -> str:
    """Suggestions for games that have not started, with the full record above them."""
    now = now or datetime.now(UTC)
    record = suggestion_record(log, tables["games"])
    count = record["result"].value_counts() if len(record) else {}
    won, lost, tied = (int(count.get(k, 0)) for k in ("win", "loss", "tie"))
    n = won + lost
    parts = ["# Spread suggestions", "", f"Updated {now:%Y-%m-%d %H:%M} UTC.", "",
             f"**Live record: {won} won, {lost} lost, {tied} tied.** "
             + (f"That is {100 * won / n:.1f}%, give or take {196 * np.sqrt(0.25 / n):.1f}. "
                if n else "") + f"Break-even at -110 is {BREAK_EVEN}%.", "",
             "Every spread where the model's estimated chance to cover beats break-even, most "
             "likely first. A suggestion marked withdrawn no longer passes on the newest numbers, "
             "but still counts in the live record.", "",
             "**Not a proven edge.** In a backtest of 2026-27 through December 29, this rule went "
             "174-185 (48.5%) against the last recorded line, which loses money, and 208-172 "
             "(54.7%) against opening lines, too few games to rule out luck.", "",
             "Check injury news first. A big gap often means the line knows something the model "
             "does not. If the spread you can get is worse than the one shown, the gap is smaller.",
             ""]
    made = first_suggestions(log)
    if len(made):
        today = f"{pd.Timestamp(now).tz_convert(config.EASTERN):%Y-%m-%d}"
        waiting = made["tip_utc"].isna() & (made["date"] >= today)
        made = made[(made["tip_utc"] > now) | waiting]
    if made.empty:
        return "\n".join([*parts, "No upcoming suggestions."]) + "\n"
    side = pd.DataFrame(made["suggestion"].tolist(), index=made.index)
    newest = log.sort_values("logged_at").drop_duplicates("game_id", keep="last").set_index(
        "game_id")[["cover_chance", "margin_gap"]].reindex(made["game_id"])
    still = np.array([still_suggested(s, None if pd.isna(c) else c, None if pd.isna(g) else g)
                      for s, c, g in zip(made["suggestion"], newest["cover_chance"],
                                         newest["margin_gap"], strict=True)])
    table = pd.DataFrame({
        "date": made["date"], "game": made["away"] + np.where(made["neutral"], " vs ", " at ")
        + made["home"],
        "suggestion": side["side"] + " " + side["spread"].map("{:+g}".format),
        "model has them": (made["margin"] * np.where(side["home_side"].astype(bool), 1, -1)).map(
            lambda m: f"{'winning' if m > 0 else 'losing'} by {abs(m):.1f}"),
        "gap": side["gap"], "chance when suggested": side["chance"].map("{:.1%}".format),
        "chance now": [f"{c:.1%}" if k else "-" for c, k in
                       zip(newest["cover_chance"], still, strict=True)],
        "still suggested": np.where(still, "yes", "**no, withdrawn**"),
        "order": side["chance"] + still})
    table = table.sort_values(["date", "order"], ascending=[True, False])
    table = table.drop(columns="order").set_index("date")
    return "\n".join([*parts, _markdown(table)]) + "\n"


def write_report(log: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> str:
    d = graded(log, tables) if len(log) else pd.DataFrame()
    parts = ["# Live results", "",
             f"Updated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. Only predictions logged before "
             "tip-off. Nothing here is a backtest.", ""]
    if d.empty:
        parts.append("No logged games have finished yet.")
    else:
        won = (d["home_win"] > 0.5) == (d["actual_margin"] > 0)
        parts += [f"- Finished games: {len(d)}",
                  f"- Picked the winner: {100 * won.mean():.1f}%",
                  f"- Average miss on the margin: "
                  f"{(d['margin'] - d['actual_margin']).abs().mean():.2f} points",
                  f"- Average miss on the total: "
                  f"{(d['total'] - d['actual_total']).abs().mean():.2f} points", "",
                  "## Against the line saved with each prediction", "",
                  _markdown(against_the_line(d)), "",
                  f"At the usual price of -110, a bettor must be right {BREAK_EVEN}% of the time "
                  "to break even. Until a group is above that by more than its margin of error, "
                  "it has not shown an edge."]
    text = "\n".join(parts) + "\n"
    (config.ROOT / "docs" / "live-results.md").write_text(text)
    (config.ROOT / "docs" / "suggestions.md").write_text(suggestions_page(log, tables))
    return text
