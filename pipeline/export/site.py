"""Write the small data files the website reads: web/public/data/*.json.

They hold only our own forecasts, basic game facts, and the middle betting line we compared with.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.evaluate import openers
from pipeline.evaluate.grade import graded, suggestion_record
from pipeline.evaluate.players import FINAL_TEST as PLAYER_TEST
from pipeline.evaluate.players import NAMES
from pipeline.evaluate.report import FINAL_TEST
from pipeline.export import live_players
from pipeline.export.live import first_suggestions, still_suggested
from pipeline.models import cover
from pipeline.models.players import SHOWN
from pipeline.models.train import FOLDER

OUT = config.ROOT / "web" / "public" / "data"
RATINGS = config.STATE / "ratings_latest.parquet"
DAYS_SHOWN = 4  # finished days kept on the games page
GAME = ["game_id", "date", "tip_utc", "home_id", "away_id", "home", "away", "neutral",
        "home_score", "away_score", "margin", "total", "home_win", "margin_range", "total_range",
        "sd_margin", "reasons", "line", "margin_gap", "cover_chance", "logged_at", "model"]


def clean(value):
    """JSON has no NaN; browsers refuse files that contain one."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    if value is pd.NaT or value is pd.NA or value is None:
        return None
    if isinstance(value, pd.Timestamp | datetime):
        return value.isoformat()
    if isinstance(value, np.generic):
        value = value.item()
    return None if isinstance(value, float) and not math.isfinite(value) else value


def save(name: str, content, folder: Path | None = None) -> None:
    folder = folder or OUT
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(clean(content), separators=(",", ":"), allow_nan=False)
    (folder / f"{name}.json").write_text(text)


def games_file(log: pd.DataFrame, games: pd.DataFrame, now: datetime) -> list[dict]:
    """The latest prediction made before tip-off for each upcoming or recent game."""
    if log.empty:
        return []
    today = pd.Timestamp(now).tz_convert(config.EASTERN).tz_localize(None).normalize()
    facts = games[["game_id", "tip_utc", "tip_known", "status", "home_score", "away_score"]]
    d = log.merge(facts.rename(columns={
        "tip_utc": "real_tip", "home_score": "home_final", "away_score": "away_final"}),
        on="game_id")
    d = d[(d["logged_at"] < d["real_tip"])
          & (pd.to_datetime(d["date"]) >= today - pd.Timedelta(days=DAYS_SHOWN))]
    d = d.sort_values("logged_at").drop_duplicates("game_id", keep="last")
    d["tip_utc"] = d["real_tip"].where(d["tip_known"])
    made = first_suggestions(log)
    first = made.set_index("game_id")["suggestion"].to_dict() if len(made) else {}
    slope = cover.load(FOLDER)
    out = []
    for row in d.sort_values(["date", "real_tip"]).to_dict("records"):
        game = {k: row.get(k) for k in GAME} | {"status": row["status"], "final": None,
                                                "suggestion": first.get(row["game_id"])}
        game["still_suggested"] = still_suggested(
            game["suggestion"], *(None if pd.isna(row.get(k)) else row[k]
                                  for k in ("cover_chance", "margin_gap")))
        line = row.get("line")
        game["odds"] = cover.odds(row["margin"], line["margin"], row["sd_margin"], slope) if (
            isinstance(line, dict)
            and not cover.looks_backwards(row["margin"], line["margin"])) else None
        if row["status"] == "final":
            game["final"] = [int(row["home_final"]), int(row["away_final"])]
        out.append(game)
    return out


def live_file(log: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> list[dict]:
    """One row per finished game. A suggested game counts at the line it was suggested at."""
    if log.empty:
        return []
    d = graded(log, tables)
    made = suggestion_record(log, tables["games"])
    first = {r["game_id"]: r for r in made.to_dict("records")}
    out = []
    for r in d.to_dict("records"):
        chance, won, pick = r.get("cover_chance"), r["covered"], None
        if r["game_id"] in first:
            s = first[r["game_id"]]
            chance, pick = s["suggestion"]["chance"], s["suggestion"]
            won = {"win": 1, "loss": 0}.get(s["result"])
        out.append({
            "game_id": r["game_id"], "date": r["date"], "home": r["home"], "away": r["away"],
            "chance": chance, "won": won, "pick": pick, "home_win": r["home_win"],
            "home_won": bool(r["actual_margin"] > 0),
            "miss": round(abs(r["margin"] - r["actual_margin"]), 1)})
    return sorted(out, key=lambda r: (r["date"], r["game_id"]))


def ratings_file(ratings: pd.DataFrame, teams: pd.DataFrame, names: pd.Series) -> list[dict]:
    """Points per 100 possessions better than an average team, at both ends."""
    season = ratings["season"].max()
    r = ratings[ratings["season"] == season].sort_values("as_of").drop_duplicates(
        "team_id", keep="last")
    t = teams[teams["season"] == season].set_index("team_id")
    r = r[r["team_id"].isin(t.index)].copy()
    r["offense"], r["defense"] = r["eff_o"], -r["eff_d"]  # so that higher is always better
    r["overall"] = r["offense"] + r["defense"]
    r = r.sort_values("overall", ascending=False).reset_index(drop=True)
    return [{"rank": i + 1, "team_id": x.team_id, "team": names.get(x.team_id, "?"),
             "conference": t.loc[x.team_id, "conference"], "games": int(x.games),
             "overall": round(x.overall, 1), "offense": round(x.offense, 1),
             "defense": round(x.defense, 1), "pace": round((x.pace_o + x.pace_d) / 2, 1)}
            for i, x in enumerate(r.itertuples())]


def backtest_file(replayed: pd.DataFrame) -> dict:
    """Spread bets as [day number, chance x 100,000,000, 1 won / 0 lost / null tie], per season."""
    out: dict[str, dict] = {"opening": {}, "last": {}}
    d = replayed[(replayed["market"] == "Spread") & (replayed["gap"].round(6) != 0)]
    for (line, season), g in d.sort_values("date").groupby(["line", "season"]):
        start = g["date"].min()
        out["opening" if "opening" in line else "last"][str(season)] = {
            "start": f"{start:%Y-%m-%d}", "end": f"{g['date'].max():%Y-%m-%d}",
            "bets": [[int((b.date - start).days), round(b.chance * 1e8),
                      None if pd.isna(b.won) else int(b.won)] for b in g.itertuples()]}
    return out


def players_file(log: pd.DataFrame, shown: list[dict], tables: dict[str, pd.DataFrame]
                 ) -> list[dict]:
    """Stat lines for the games on the site: [middle of the forecast, low, high] per stat."""
    if log.empty:
        return []
    games = {g["game_id"]: g for g in shown}
    d = log[log["game_id"].isin(games)]
    p = tables["player_games"]
    p = p[p["season"] == p["season"].max()]
    names = p.drop_duplicates("player_id", keep="last").set_index("player_id")["player"]
    d = live_players.graded(d, p, tables["games"]).set_index(["game_id", "player_id"]) if len(
        d) else d
    out = []
    for r in log[log["game_id"].isin(games)].to_dict("records"):
        g, key = games[r["game_id"]], (r["game_id"], r["player_id"])
        real = d.loc[key] if key in d.index else None
        home = r["team_id"] == g["home_id"]
        out.append({
            "player_id": r["player_id"], "name": names.get(r["player_id"], "Unknown player"),
            "game_id": r["game_id"], "date": r["date"], "home_side": bool(home),
            "team": g["home"] if home else g["away"], "opponent": g["away"] if home else g["home"],
            "play": r["play"],
            "stats": {s: [r[s], r[f"{s}_low"], r[f"{s}_high"]] for s in SHOWN},
            "average": averages(p, r["player_id"], r["date"]),
            "real": None if real is None or pd.isna(real["pts_real"]) else
            {s: real[f"{s}_real"] for s in SHOWN}})
    return out


def averages(p: pd.DataFrame, player: int, date: str) -> dict:
    """Season and last-5 averages before the game, for comparison."""
    if "_by_player" not in p.attrs:
        played = p[p["min"] > 0].assign(reb=lambda t: t["oreb"] + t["dreb"]).sort_values("date")
        played[SHOWN] = played[SHOWN].astype("float64")
        p.attrs["_by_player"] = dict(list(played.groupby("player_id")[["date", *SHOWN]]))
    mine = p.attrs["_by_player"].get(player)
    if mine is None:
        return {}
    mine = mine[mine["date"] < date]
    return {s: [round(mine[s].mean(), 1), round(mine[s].tail(5).mean(), 1)] for s in SHOWN}


def player_record(log: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> dict:
    """How live stat lines did, for players who played, against their season average."""
    if log.empty:
        return {"players": 0, "stats": {}}
    d = live_players.graded(log, tables["player_games"], tables["games"])
    if d.empty:
        return {"players": 0, "stats": {}}
    d = d[d["min_real"].notna() & (d["played"] >= 3) & (d["min_avg"] >= 10)]
    return {"players": len(d), "stats": {NAMES[s]: {
        "the model": (d[s] - d[f"{s}_real"]).abs().mean(),
        "season average": (d[f"{s}_avg"] - d[f"{s}_real"]).abs().mean(),
        "inside range %": 100 * d[f"{s}_real"].between(d[f"{s}_low"], d[f"{s}_high"]).mean()}
        for s in SHOWN} if len(d) else {}}


def run(log: pd.DataFrame, tables: dict[str, pd.DataFrame], folder: Path | None = None,
        now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    games = tables["games"]
    shown, live = games_file(log, games, now), live_file(log, tables)
    finals = games[games["status"] == "final"]
    meta = {"updated": now.isoformat(timespec="seconds"),
            "season": config.current_season(now.astimezone(config.EASTERN)),
            "results_through": f"{finals['date'].max():%Y-%m-%d}",
            "last_prediction": log["logged_at"].max() if len(log) else None,
            "model": log.sort_values("logged_at")["model"].iloc[-1] if len(log) else None,
            "break_even": cover.BREAK_EVEN,
            "next_game": min((f"{d:%Y-%m-%d}" for d in
                              games.loc[games["status"] == "scheduled", "date"]
                              if d >= pd.Timestamp(now).tz_convert(config.EASTERN)
                              .tz_localize(None).normalize()), default=None)}
    save("meta", meta, folder)
    save("games", shown, folder)
    save("live", live, folder)
    lines = live_players.read_log(games)
    save("players", players_file(lines, shown, tables), folder)
    test = json.loads(PLAYER_TEST.read_text()) if PLAYER_TEST.exists() else None
    save("player_report", {"test": test, "live": player_record(lines, tables)}, folder)
    picks = openers.results(openers.read(), games)
    totals = openers.summary(picks)
    waiting = picks[picks["ahead"].isna()].tail(40) if len(picks) else picks
    save("openers", totals | {
        "verdict": openers.verdict(totals),
        "waiting": waiting[["game_id", "date", "home", "away", "side", "spread", "opener",
                            "next_spread", "last_spread", "seen_at"]].astype(object).where(
            waiting.notna(), None).to_dict("records") if len(waiting) else []}, folder)
    save("report", json.loads(FINAL_TEST.read_text()), folder)
    if RATINGS.exists():
        names = pd.read_csv(config.REFERENCE / "teams.csv").set_index("team_id")["name"]
        save("ratings", ratings_file(pd.read_parquet(RATINGS), tables["team_seasons"], names),
             folder)
    return {"games": len(shown), "finished": len(live)}
