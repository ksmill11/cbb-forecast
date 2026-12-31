"""A paper test of betting early: predictions/lines/<season>/<run time>.jsonl.

Several times a day we save the spread of every game that has not started. The first time a game's
spread is seen, the usual rule decides at once whether to pick a side. Later looks show whether that
price was still there. Nothing here is a real bet, and lines never change a forecast.

The rules below were fixed on 2026-12-30, before the first game that counts.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.build import lines_table
from pipeline.export import live
from pipeline.models import cover
from pipeline.teams import TeamTable

LOG = config.ROOT / "predictions" / "lines"
START = "2026-12-31"  # the first date that counts
ENOUGH = 300  # picks needed before drawing a conclusion
LATER = timedelta(minutes=20)  # two looks closer together than this are one look
WIN = 100 / 110


def look(log: pd.DataFrame, raw: pd.DataFrame, now: datetime, slope: float,
         seen: set[int], teams: TeamTable) -> list[dict]:
    """One row for every game that has a spread and certainly has not started."""
    if log.empty or raw.empty:
        return []
    f = log[log["logged_at"] <= now].sort_values("logged_at").drop_duplicates(
        "game_id", keep="last").copy()
    f["date"], f["season"] = pd.to_datetime(f["date"]), config.current_season(now)
    lines = live.current_lines(lines_table(raw, f, teams))
    f = f[f["game_id"].isin(lines.index) & live.predictable(
        f.assign(status="scheduled", tip_known=f["tip_utc"].notna()), now)]
    rows = []
    for g in f.itertuples():
        x = lines.loc[g.game_id]
        margin = live.middle_line(g.margin, x["low"], x["high"])
        gap, pick = g.margin - margin, None
        if g.game_id not in seen and gap and not cover.looks_backwards(g.margin, margin):
            likely = cover.chance(gap, g.sd_margin, slope)
            if likely > cover.BREAK_EVEN:
                pick = {"home_side": bool(gap > 0), "side": g.home if gap > 0 else g.away,
                        "spread": -margin if gap > 0 else margin, "chance": round(likely, 4)}
        rows.append({
            "game_id": int(g.game_id), "logged_at": now.isoformat(timespec="seconds"),
            "date": f"{g.date:%Y-%m-%d}", "home": g.home, "away": g.away,
            "tip_utc": g.tip_utc.isoformat() if pd.notna(g.tip_utc) else None,
            "forecast": round(g.margin, 1), "forecast_at": g.logged_at.isoformat(),
            "low": x["low"], "high": x["high"], "books": int(x["books"]),
            "open": None if pd.isna(x["open_margin"]) else x["open_margin"],
            "first": g.game_id not in seen, "pick": pick})
    return rows


def write(rows: list[dict], folder: Path | None = None) -> Path | None:
    if not rows:
        return None
    at = datetime.fromisoformat(rows[0]["logged_at"])
    path = (folder or LOG) / str(config.current_season(at)) / f"{at:%Y%m%dT%H%M%SZ}.jsonl"
    text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as handle:
        handle.write(text)
    return path


def read(folder: Path | None = None) -> pd.DataFrame:
    rows = [json.loads(line) for path in sorted((folder or LOG).glob("*/*.jsonl"))
            for line in path.read_text().splitlines()]
    d = pd.DataFrame(rows)
    if len(d):
        d["logged_at"] = pd.to_datetime(d["logged_at"], utc=True)
    return d


def results(looks: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """One row per paper pick, with the price at later looks and how each would have ended."""
    if looks.empty:
        return pd.DataFrame()
    g = games.set_index("game_id")
    d = looks[(looks["date"] >= START) & looks["game_id"].isin(g.index)]
    d = d[d["logged_at"] < d["game_id"].map(g["tip_utc"])].sort_values("logged_at")
    out = []
    for game, x in d.groupby("game_id"):
        first = x.iloc[0]
        if not first["pick"]:
            continue
        pick, sign = first["pick"], 1 if first["pick"]["home_side"] else -1

        def price(row: pd.Series, sign: int = sign) -> float:
            """What our side gets, from the same middle spread that made the pick."""
            return -sign * live.middle_line(row["forecast"], row["low"], row["high"])

        later = x[x["logged_at"] >= first["logged_at"] + LATER]
        row = {"game_id": int(game), "date": first["date"], "home": first["home"],
               "away": first["away"], "side": pick["side"], "spread": pick["spread"],
               "chance": pick["chance"], "seen_at": first["logged_at"],
               "hours_before": (g.loc[game, "tip_utc"] - first["logged_at"]).total_seconds() / 3600,
               "opener": None if pd.isna(first["open"]) else -sign * first["open"],
               "next_spread": price(later.iloc[0]) if len(later) else None,
               "last_spread": price(later.iloc[-1]) if len(later) else None,
               "status": g.loc[game, "status"], "ahead": None}
        if row["status"] == "final":
            row["ahead"] = sign * float(g.loc[game, "home_score"] - g.loc[game, "away_score"])
        out.append(row)
    r = pd.DataFrame(out)
    if r.empty:
        return r
    for name in ("opener", "next_spread", "last_spread", "ahead"):
        r[name] = r[name].astype("float64")
    r["gained"] = r["spread"] - r["last_spread"]  # above 0: we got the better number
    return r.sort_values(["date", "seen_at"]).reset_index(drop=True)


def bets(ahead: pd.Series, spread: pd.Series) -> dict:
    end = (ahead + spread).dropna()
    won, lost = int((end > 0).sum()), int((end < 0).sum())
    n = won + lost
    return {"won": won, "lost": lost, "tied": int((end == 0).sum()),
            "win_rate": won / n if n else None, "units": won * WIN - lost,
            "error": 1.96 * float(np.sqrt(0.25 / n)) if n else None}


def summary(r: pd.DataFrame) -> dict:
    if r.empty:
        return {"start": START, "enough": ENOUGH, "picks": 0, "finished": 0}
    again, last = r[r["next_spread"].notna()], r["gained"].dropna()
    spread = last.std() / np.sqrt(len(last)) if len(last) > 1 else np.nan
    return {
        "start": START, "enough": ENOUGH, "picks": len(r),
        "finished": int(r["ahead"].notna().sum()),
        "first_price": bets(r["ahead"], r["spread"]),
        "one_look_later": bets(again["ahead"], again["next_spread"]),
        "still_there": float((again["next_spread"] >= again["spread"]).mean()) if len(again)
        else None,
        "points_gained": float(last.mean()) if len(last) else None,
        "points_error": None if pd.isna(spread) else float(1.96 * spread),
        "hours_before": float(r["hours_before"].median())}


def verdict(s: dict) -> str:
    """The question was fixed in advance, so the answer cannot be chosen to suit the results."""
    done = s["finished"]
    if done < ENOUGH:
        return f"Too early to say: {done} of {ENOUGH} picks have finished."
    later = s["one_look_later"]
    price = s["points_gained"] is not None and s["points_gained"] - (s["points_error"] or 0) > 0
    if later["win_rate"] is not None and later["win_rate"] > cover.BREAK_EVEN and price:
        return "Passed: it made money even at the price one look later, and beat the last line."
    return "Failed: the early prices did not hold up well enough to bet on."


def page(r: pd.DataFrame, s: dict) -> str:
    text = ["# Paper test: betting when lines open", "",
            f"Updated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. **No real money.** Games from "
            f"{START} on.", "",
            f"**{verdict(s)}**", "", "## The rules, fixed on 2026-12-30", "",
            "- Lines are checked about 9 times a day (12 planned at first; changed on 2026-12-30, "
            "before any game counted, to save data calls). The first time a game's spread is seen, the "
            "usual suggestion rule picks a side or passes. That choice is final.",
            "- Each pick is graded at 1 unit and -110, at the spread first seen and again at the "
            "spread one look later. The second is the fairer test of what a person could get.",
            "- The first spread we see may not be the true opener, which can come and go between "
            "looks.",
            f"- No verdict before {ENOUGH} finished picks. It passes only if picks beat 52.4% at "
            "the price one look later, and the first price was reliably better than the last one. "
            "The model may relearn during the test.",
            "- From 2026-12-31 the forecasts also use some conferences' public availability "
            "reports. The rules above did not change.", ""]
    if not s["picks"]:
        return "\n".join([*text, "No picks yet."]) + "\n"

    def line(name: str, b: dict) -> str:
        rate = f"{100 * b['win_rate']:.1f}%, give or take {100 * b['error']:.1f}" if b[
            "win_rate"] is not None else "none finished"
        return f"- {name}: {b['won']}-{b['lost']}-{b['tied']} ({rate}), {b['units']:+.1f} units"

    text += ["## So far", "", f"- Picks: {s['picks']}, of which {s['finished']} have finished",
             line("At the first spread seen", s["first_price"]),
             line("At the spread one look later", s["one_look_later"])]
    if s["still_there"] is not None:
        text.append(f"- Spread still as good one look later: {100 * s['still_there']:.0f}%")
    if s["points_gained"] is not None:
        text.append(f"- First spread against the last one seen: {s['points_gained']:+.2f} points "
                    "for our side on average")
    text += ["", "| date | game | pick | hours before | one look later | last | result |",
             "|---|---|---|---:|---:|---:|---|"]

    def show(x: float) -> str:
        return "-" if pd.isna(x) else f"{x:+g}"

    for x in r.iloc[::-1].itertuples():
        end = x.ahead + x.spread
        result = "waiting" if pd.isna(end) else "won" if end > 0 else "lost" if end < 0 else "tied"
        text.append(f"| {x.date} | {x.away} at {x.home} | {x.side} {x.spread:+g} | "
                    f"{x.hours_before:.0f} | {show(x.next_spread)} | {show(x.last_spread)} | "
                    f"{result} |")
    return "\n".join(text) + "\n"


def write_page(games: pd.DataFrame, folder: Path | None = None) -> dict:
    r = results(read(folder), games)
    s = summary(r)
    (config.ROOT / "docs" / "opening-lines.md").write_text(page(r, s))
    return s
