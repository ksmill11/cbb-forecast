"""CollegeBasketballData.com API: teams, venues and betting lines.

We call the documented REST endpoints directly rather than through the `cbbd` package so that
every attempt, retries included, passes through one call counter.

Terms (https://collegebasketballdata.com/terms): derived predictions may be published; raw API
data may not. Betting lines are a benchmark only and must never become a model feature.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from pipeline import config
from pipeline.sources.base import Source, SourceUnavailable

API = "https://api.collegebasketballdata.com"
MAX_ROWS = 3000  # /lines and /games return at most this many games per call


class BudgetExceeded(SourceUnavailable):
    pass


class CallBudget:
    """Counts calls per calendar month (UTC, matching the API's reset) and stops at the cap."""

    def __init__(self, path: Path | None = None, cap: int = config.CBBD_MONTHLY_CAP):
        self.path = path or config.STATE / "cbbd_calls.json"
        self.cap = cap
        self._lock = threading.Lock()

    @staticmethod
    def month() -> str:
        return datetime.now(UTC).strftime("%Y-%m")

    def used(self) -> int:
        return self._read().get(self.month(), 0)

    def _read(self) -> dict[str, int]:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def _write(self, count: int) -> None:
        counts = self._read() | {self.month(): count}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(counts, indent=1))

    def sync(self, used_by_account: int) -> None:
        """Trust the account's own total if it is higher (e.g. our saved count was lost)."""
        with self._lock:
            if used_by_account > self.used():
                self._write(used_by_account)

    def spend(self) -> None:
        with self._lock:
            used = self.used()
            if used >= self.cap:
                raise BudgetExceeded(f"cbbd: monthly cap of {self.cap} calls reached")
            self._write(used + 1)


class CBBD(Source):
    name = "cbbd"
    min_interval = 0.5

    def __init__(self, *args, budget: CallBudget | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.budget = budget or CallBudget()
        self.key = os.environ.get("CBBD_API_KEY", "").strip()

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}", "Accept": "application/json"}

    def before_request(self) -> None:
        if not self.key:
            raise SourceUnavailable("cbbd: CBBD_API_KEY is not set")
        self.budget.spend()

    def account(self) -> dict:
        """Read the account's own usage total. The API documents this as free of charge."""
        if not self.key:
            raise SourceUnavailable("cbbd: CBBD_API_KEY is not set")
        response = self.session.get(f"{API}/info", headers=self.headers(), timeout=30)
        response.raise_for_status()
        info = response.json()
        self.budget.sync(int(info["usedCalls"]))
        return info

    def _json(self, endpoint: str, filename: str, params: dict | None = None, **kwargs) -> list:
        def is_list(body: bytes) -> None:
            if not isinstance(json.loads(body), list):
                raise ValueError("expected a JSON list")

        fetched = self.download(
            f"{API}{endpoint}", filename, params=params, validate=is_list, **kwargs
        )
        rows = json.loads(fetched.path.read_text())
        for row in rows:
            row["_seen_at"] = fetched.fetched_at.isoformat()
        return rows

    def teams(self, season: int) -> pd.DataFrame:
        """Division I teams for a season. `sourceId` is the ESPN team id."""
        age = 24 * 14 if season >= config.current_season() else None
        rows = self._json("/teams", f"teams_{season}.json", {"season": season}, max_age_hours=age)
        return pd.DataFrame([{
            "season": season,
            "espn_id": int(r["sourceId"]),
            "cbbd_id": int(r["id"]),
            "school": r["school"],
            "abbreviation": r["abbreviation"],
            "conference": r["conference"],
            "venue_id": r["currentVenueId"],
        } for r in rows])

    def rosters(self, season: int) -> pd.DataFrame:
        """Who is on each team. `sourceId` values are ESPN ids, which follow transfers."""
        age = 24 * 7 if season >= config.current_season() else None
        rows = self._json("/teams/roster", f"rosters_{season}.json", {"season": season},
                          max_age_hours=age)
        return pd.DataFrame([{
            "season": season, "team_id": int(t["teamSourceId"]), "player_id": int(p["sourceId"]),
            "player": p["name"], "position": p["position"], "height": p["height"],
            "first_season": p["startSeason"],
        } for t in rows for p in t["players"] if p["sourceId"]])

    def recruiting(self, season: int) -> pd.DataFrame:
        """Rating of the recruiting class that arrives for `season` (the class of season - 1)."""
        rows = self._json("/recruiting/teams", f"recruiting_{season}.json", {"year": season - 1})
        return pd.DataFrame([{
            "season": season, "cbbd_id": r["teamId"], "recruit_rating": float(r["rating"] or 0),
        } for r in rows], columns=["season", "cbbd_id", "recruit_rating"])

    def lines(self, season: int) -> pd.DataFrame:
        """Betting lines, one row per game and provider."""
        return flatten_lines(self._by_window("/lines", "lines", season))

    def lines_soon(self, now: datetime) -> pd.DataFrame:
        """Lines for games around `now` only. Usually one call, two when half-months meet."""
        season, found = config.current_season(now), []
        for start, end in windows(season):
            if start <= now + timedelta(days=2) and end >= now - timedelta(days=1):
                found += self._window("/lines", "lines", start, end, 0.2)
        return flatten_lines(found)

    def games(self, season: int) -> pd.DataFrame:
        """Game list, used to find games missing from the bulk files."""
        return flatten_games(self._by_window("/games", "games", season))

    def _by_window(self, endpoint: str, label: str, season: int) -> list[dict]:
        """Fetch a season in half-month windows, so no call reaches the row limit."""
        found, today = [], datetime.now(UTC)
        for start, end in windows(season):
            if start > today + timedelta(days=2):  # tomorrow can fall in the next half-month
                break
            # A window is final once it has been over for three days.
            age = None if end < today - timedelta(days=3) else 1
            name = f"{label}_{start:%Y%m%d}.json"
            saved = self._saved(self.dir / name, self.dir / f"{name}.meta.json")
            if age is None and saved and saved.fetched_at < end + timedelta(days=3):
                age = 0  # saved while games were still being played, so fetch once more
            found += self._window(endpoint, label, start, end, age)
        return found

    def _window(self, endpoint: str, label: str, start: datetime, end: datetime,
                age: float | None) -> list[dict]:
        rows = self._json(endpoint, f"{label}_{start:%Y%m%d}.json", {
            "startDateRange": f"{start:%Y-%m-%dT%H:%M:%SZ}",
            "endDateRange": f"{end:%Y-%m-%dT%H:%M:%SZ}",
        }, max_age_hours=age)
        if len(rows) >= MAX_ROWS:
            raise ValueError(f"cbbd {label} {start:%Y-%m-%d}: hit the {MAX_ROWS}-row limit")
        return rows


def windows(season: int) -> list[tuple[datetime, datetime]]:
    """Half-month windows covering November to mid-April, with no gaps or overlaps."""
    starts = [datetime(season - (month > 6), month, day, tzinfo=UTC)
              for month in (11, 12, 1, 2, 3, 4) for day in (1, 16)]
    return [(a, b - timedelta(seconds=1)) for a, b in zip(starts, starts[1:], strict=False)]


GAME_COLUMNS = ["game_id", "season", "start_utc", "status", "neutral", "conference_game",
                "postseason", "home_id", "away_id", "home_score", "away_score", "periods",
                "venue_city", "venue_state"]


def flatten_games(rows: list[dict]) -> pd.DataFrame:
    """`sourceId` is the ESPN game id. Teams are still CollegeBasketballData ids here."""
    frame = pd.DataFrame([{
        "game_id": int(g["sourceId"]),
        "season": g["season"],
        "start_utc": g["startDate"],
        "status": g["status"],
        "neutral": bool(g["neutralSite"]),
        "conference_game": bool(g["conferenceGame"]),
        "postseason": g["seasonType"] == "postseason",
        "home_id": g["homeTeamId"],
        "away_id": g["awayTeamId"],
        "home_score": g["homePoints"],
        "away_score": g["awayPoints"],
        "periods": len(g["homePeriodPoints"] or []),
        "venue_city": g["city"],
        "venue_state": g["state"],
    } for g in rows if g["sourceId"]], columns=GAME_COLUMNS)
    frame["start_utc"] = pd.to_datetime(frame["start_utc"], utc=True)
    return frame


LINE_COLUMNS = ["cbbd_game_id", "season", "start_utc", "home_cbbd_id", "away_cbbd_id",
                "provider", "spread", "total", "home_moneyline", "away_moneyline",
                "spread_open", "total_open", "seen_at"]


def flatten_lines(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame([{
        "cbbd_game_id": g["gameId"],
        "season": g["season"],
        "start_utc": g["startDate"],
        "home_cbbd_id": g["homeTeamId"],
        "away_cbbd_id": g["awayTeamId"],
        "provider": line["provider"],
        "spread": line["spread"],  # negative means the home team is favoured
        "total": line["overUnder"],
        "home_moneyline": line["homeMoneyline"],
        "away_moneyline": line["awayMoneyline"],
        "spread_open": line["spreadOpen"],
        "total_open": line["overUnderOpen"],
        "seen_at": g.get("_seen_at"),  # when we downloaded it
    } for g in rows for line in g["lines"]], columns=LINE_COLUMNS)
    # Set explicitly so that a window without lines still joins cleanly with the others.
    frame["start_utc"] = pd.to_datetime(frame["start_utc"], utc=True)
    return frame
