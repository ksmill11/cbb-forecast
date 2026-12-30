"""Log live player stat lines before tip-off: predictions/players/<season>/<run time>.jsonl.

One row per game. Only games on the current day are logged, to keep the files small.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import config
from pipeline.features.players import build_player_rows
from pipeline.models.players import SHOWN, PlayerModel, add_context

LOG = config.ROOT / "predictions" / "players"
CHANCE = {"out": 0.0, "doubtful": 0.25, "available": 1.0}
FIELDS = ["player_id", "play", *SHOWN, *(f"{s}_{e}" for s in SHOWN for e in ("low", "high"))]


def forced(rows: pd.DataFrame, overrides: pd.DataFrame, names: pd.Series) -> pd.Series:
    """Chance to play for players listed in manual/overrides.csv; empty for everyone else."""
    out = pd.Series(np.nan, index=rows.index)
    if overrides.empty:
        return out
    ids = pd.read_csv(config.REFERENCE / "teams.csv").set_index("name")["team_id"]
    who = rows["player_id"].map(names).str.casefold()
    for o in overrides.itertuples():
        if o.status in CHANCE:
            out[(rows["date"] == o.game_date) & (rows["team_id"] == ids[o.team])
                & (who == o.player.casefold())] = CHANCE[o.status]
    return out


def predict(tables: dict[str, pd.DataFrame], features: pd.DataFrame, logged: list[dict],
            model: PlayerModel, overrides: pd.DataFrame) -> list[dict]:
    """Stat lines for the games in `logged` (rows of the game log) that are played today."""
    if not logged:
        return []
    now = datetime.fromisoformat(logged[0]["logged_at"])
    today = f"{now.astimezone(config.EASTERN):%Y-%m-%d}"
    games = {r["game_id"]: r for r in logged if r["date"] == today}
    f = features[features["game_id"].isin(games)]
    if f.empty:
        return []
    rows = build_player_rows(tables, [int(f["season"].max())], [pd.Timestamp(today)])
    if rows.empty:
        return []
    rows = add_context(rows, f).reset_index(drop=True)
    names = tables["player_games"].drop_duplicates("player_id", keep="last").set_index(
        "player_id")["player"]
    rows["force"] = forced(rows, overrides, names)
    p = model.predict(rows)
    p = p.join(model.ranges(p)).assign(player_id=rows["player_id"], game_id=rows["game_id"],
                                       team_id=rows["team_id"])
    p = p[(p["min"] >= 8) | (rows["avg_min"] >= 10)].sort_values("min", ascending=False)
    whole = [c for c in FIELDS if c == "player_id" or c.endswith(("_low", "_high"))]
    out = []
    for game, g in p.groupby("game_id"):
        g = g.round(dict.fromkeys(["play", *SHOWN], 2)).astype(dict.fromkeys(whole, "int64"))
        out.append({"game_id": int(game), "logged_at": logged[0]["logged_at"],
                    "model": model.version, "date": today, "fields": FIELDS,
                    "teams": {str(t): side[FIELDS].astype(object).to_numpy().tolist()
                              for t, side in g.groupby("team_id")}})
    return out


def write_log(rows: list[dict], folder: Path | None = None) -> Path | None:
    if not rows:
        return None
    logged = datetime.fromisoformat(rows[0]["logged_at"])
    season = config.current_season(logged.astimezone(config.EASTERN))
    path = (folder or LOG) / str(season) / f"{logged:%Y%m%dT%H%M%SZ}.jsonl"
    text = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as handle:
        handle.write(text)
    return path


def read_log(games: pd.DataFrame, folder: Path | None = None) -> pd.DataFrame:
    """One row per player: the last stat line logged before the game really started."""
    tips = games.set_index("game_id")["tip_utc"].to_dict()
    best: dict[int, dict] = {}
    for path in sorted((folder or LOG).glob("*/*.jsonl")):
        for line in path.read_text().splitlines():
            row = json.loads(line)
            tip = tips.get(row["game_id"])
            if tip is not None and pd.Timestamp(row["logged_at"]) < tip:
                best[row["game_id"]] = row  # files are in time order, so the last one wins
    frames = [pd.DataFrame(lines, columns=row["fields"]).assign(
        game_id=game, team_id=int(team), date=row["date"])
        for game, row in best.items() for team, lines in row["teams"].items()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def graded(log: pd.DataFrame, player_games: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Add what each player did, and their season average before that game."""
    if log.empty:
        return log
    final = games.loc[games["status"] == "final", "game_id"]
    p = player_games[player_games["season"] == player_games["season"].max()]
    p = p[p["min"] > 0].copy()
    p["reb"] = p["oreb"] + p["dreb"]
    p[SHOWN] = p[SHOWN].astype("float64")
    p["player_id"] = p["player_id"].astype("int64")
    d = log[log["game_id"].isin(final)].merge(
        p[["game_id", "player_id", *SHOWN]], on=["game_id", "player_id"], how="left",
        suffixes=("", "_real"))
    before = p.sort_values("date").groupby(["player_id", "date"])[SHOWN].agg(["sum", "count"])
    total = before.groupby(level=0).cumsum()
    prior = pd.DataFrame({f"{s}_avg": total[s]["sum"] / total[s]["count"] for s in SHOWN})
    prior["played"] = total["min"]["count"]
    left = d.assign(at=pd.to_datetime(d["date"]).astype("datetime64[ns]")).sort_values("at")
    right = prior.reset_index().rename(columns={"date": "at"}).sort_values("at")
    right["at"] = right["at"].astype("datetime64[ns]")
    return pd.merge_asof(left, right, on="at", by="player_id", allow_exact_matches=False)
