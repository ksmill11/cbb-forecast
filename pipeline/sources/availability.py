"""Official player availability reports that conferences publish for the public.

Used: Sun Belt (its own report file), Missouri Valley and Mountain West (HD Intelligence's public
report pages, linked from both conference sites). No terms forbidding this were found on 2026-12-30.
Not used: the SEC, whose site terms forbid automated collection, and sites that refuse automated
requests (ACC, Big Ten, Big 12, American, Atlantic 10, MAC). Do not route around those.

The reports themselves stay in data/, which is never committed or published.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata

import pandas as pd

from pipeline import config
from pipeline.sources.base import Source, SourceUnavailable
from pipeline.sources.overrides import COLUMNS

log = logging.getLogger(__name__)

SUN_BELT = ("https://sbcautostorage.blob.core.windows.net/availability-reports/"
            "sbc-mens-basketball/prod/report.json")
# The archive is filled in after games are played. The published page holds the next games' reports.
HDI = "https://app.hdintelligence.com/api/get-archive-public"
HDI_LIVE = "https://app.hdintelligence.com/api/get-publish-public"
HDI_CONFERENCES = ("MVC", "MWC")
STATUS = {"out": "out", "out for season": "out", "doubtful": "doubtful",
          "questionable": "questionable", "game time decision": "questionable",
          "probable": "available", "available": "available"}
SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv)\b")


def unaccented(name: str) -> str:
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()


def simple(name: str) -> str:
    """A name without accents, punctuation, suffixes or capitals, for matching."""
    plain = unaccented(name).lower()
    return re.sub(r"[^a-z]", "", SUFFIX.sub("", plain.replace(".", "")))


def is_object(body: bytes) -> None:
    if not isinstance(json.loads(body), dict):
        raise ValueError("expected a JSON object")


class Availability(Source):
    name = "availability"
    min_interval = 2.0
    retries = 2
    timeout = 20

    def sun_belt(self) -> pd.DataFrame:
        saved = self.download(SUN_BELT, "sun_belt.json", max_age_hours=0.5, validate=is_object)
        return parse_sun_belt(json.loads(saved.path.read_text()))

    def hdi(self, conference: str) -> pd.DataFrame:
        body = {"sport": "Men's Basketball", "organization": conference, "conference": conference}
        saved = self.download(HDI, f"hdi_{conference}.json", max_age_hours=0.5,
                              validate=is_object, post=body)
        live = self.download(HDI_LIVE, f"hdi_live_{conference}.json", max_age_hours=0.5,
                             validate=is_object, post=body)
        found = [parse_hdi(json.loads(saved.path.read_text())),
                 parse_hdi_live(json.loads(live.path.read_text()))]
        found = [f for f in found if len(f)]
        return pd.concat(found, ignore_index=True) if found else pd.DataFrame(columns=COLUMNS)

    def reports(self) -> pd.DataFrame:
        """Every report we can read. A source that fails is skipped, with a visible warning."""
        found = []
        for label, read in [("Sun Belt", self.sun_belt),
                            *((c, lambda c=c: self.hdi(c)) for c in HDI_CONFERENCES)]:
            try:
                found.append(read())
            except (SourceUnavailable, ValueError, KeyError, TypeError) as error:
                warn(f"{label} availability report not read: {error}")
        found = [f for f in found if len(f)]
        return pd.concat(found, ignore_index=True) if found else pd.DataFrame(columns=COLUMNS)


def warn(text: str) -> None:
    log.warning(text)
    print(f"::warning::{text}")  # GitHub shows this on the run's page


def frame(rows: list[dict]) -> pd.DataFrame:
    d = pd.DataFrame(rows, columns=COLUMNS)
    status = d["status"].astype(str).str.strip().str.lower()
    d["status"] = status.map(STATUS)
    unknown = sorted(set(status[d["status"].isna()]))
    if unknown:
        warn(f"availability reports use a status we do not know: {unknown}")
    d["game_date"] = pd.to_datetime(d["game_date"])
    return d[d["status"].notna()].reset_index(drop=True)


def parse_sun_belt(report: dict) -> pd.DataFrame:
    return frame([{"game_date": g["dateISO"], "team": g[side]["name"], "player": p["name"],
                   "status": p["status"], "note": "Sun Belt report",
                   "entered_at": g["updatedAtUTC"]}
                  for g in report["games"] for side in ("home", "away")
                  for p in g[side]["players"]])


def parse_hdi(report: dict) -> pd.DataFrame:
    """The game-day status replaces the one from the night before."""
    rows = []
    for r in report.get("data") or []:
        told = [s for s in (r.get("Game Day"), r.get("Initial")) if s and s.strip() != "-"]
        if not told:  # "-" means not reported yet
            continue
        date = pd.to_datetime(r["Week"], format="%a, %d %b %Y %H:%M:%S GMT")
        rows.append({"game_date": date, "team": r["TeamDisplay"], "player": r["Player"],
                     "status": told[0], "note": "conference report",
                     "entered_at": None})
    return frame(rows)


def parse_hdi_live(report: dict) -> pd.DataFrame:
    """Reports for the next games, by game number. Every player is listed, healthy ones too."""
    rows = [{"game_date": game["footer"]["date"], "team": side["teamDisplayName"],
             "player": re.sub(r"^\s*#\d+\s*", "", p["name"]), "status": p["status"],
             "note": "conference report", "entered_at": None}
            for game in report.values() if isinstance(game, dict)  # skips "_nextReportDate"
            for side in game["games"] for p in side["rows"]]
    return frame(rows)


def returning(player_games: pd.DataFrame) -> set[tuple]:
    """Regulars who missed their team's last game, as (team_id, player)."""
    found = set()
    for team, p in player_games.groupby("team_id"):
        last = p[["date", "game_id"]].drop_duplicates().sort_values("date")["game_id"].tail(10)
        recent = p[p["game_id"].isin(last) & (p["min"] > 0)]
        minutes = recent.groupby("player")["min"].sum() / len(last)
        played = set(recent.loc[recent["game_id"] == last.iloc[-1], "player"])
        found |= {(team, name) for name in minutes.index[minutes >= 4] if name not in played}
    return found


def combine(manual: pd.DataFrame, reports: pd.DataFrame, player_games: pd.DataFrame,
            today: pd.Timestamp) -> pd.DataFrame:
    """Reports for upcoming games in the shape of manual/overrides.csv. Manual entries win."""
    r = reports[pd.to_datetime(reports["game_date"]) >= today].copy()
    if r.empty:
        return manual
    teams = pd.read_csv(config.REFERENCE / "teams.csv")
    names = pd.read_csv(config.REFERENCE / "team_names.csv")
    # An alias can be shared by two schools, so only names with one meaning are used.
    plain = teams["name"].map(unaccented)  # one report writes "San Jose State", for example
    known = pd.concat([names[["source_name", "team_id"]],
                       teams.assign(plain=plain)[["plain", "team_id"]].set_axis(
                           ["source_name", "team_id"], axis=1),
                       teams[["name", "team_id"]].set_axis(["source_name", "team_id"], axis=1),
                       teams[["abbreviation", "team_id"]].set_axis(["source_name", "team_id"],
                                                                 axis=1)]).drop_duplicates()
    ids = teams.set_index("name")["team_id"].to_dict()
    alone = known[~known.duplicated("source_name", keep=False)]
    ids = dict(zip(alone["source_name"], alone["team_id"], strict=True)) | ids
    r["team_id"] = r["team"].map(ids)
    if r["team_id"].isna().any():
        warn("availability reports name teams we cannot match: "
             f"{sorted(set(r.loc[r['team_id'].isna(), 'team']))}. "
             "Add them to manual/team_aliases.csv")
        r = r[r["team_id"].notna()]
    r["team"] = r["team_id"].map(teams.set_index("team_id")["name"])
    now = player_games[player_games["season"] == config.current_season(today)]
    who = now[["team_id", "player"]].drop_duplicates()
    who = who.assign(key=who["player"].map(simple)).drop_duplicates(["team_id", "key"], keep=False)
    r = r.assign(key=r["player"].map(simple)).drop(columns="player").merge(
        who, on=["team_id", "key"], how="left")
    # Someone who has not played this season changes nothing: the ratings never included them.
    r = r[r["player"].notna()].drop_duplicates(["game_date", "team", "player"], keep="last")
    # "Available" is news only for a regular who missed the last game.
    back = returning(now[now["team_id"].isin(set(r["team_id"]))])
    r = r.loc[[s != "available" or k in back for s, k in
               zip(r["status"], zip(r["team_id"], r["player"], strict=True), strict=True)]]
    mine = set(zip(manual["game_date"], manual["team"], manual["player"].map(simple), strict=True))
    keep = [k not in mine for k in zip(r["game_date"], r["team"], r["key"], strict=True)]
    r = r.loc[keep]
    return pd.concat([manual, r[COLUMNS]], ignore_index=True) if len(r) else manual
