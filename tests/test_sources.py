"""Downloading: caching, retries, stale fallback and the API call limit. No network used."""

import io
import json
import zipfile
from datetime import UTC, datetime

import pandas as pd
import pytest
import requests

from pipeline.sources import base, cbbd
from pipeline.sources.base import Source, SourceUnavailable
from pipeline.sources.cbbd import CBBD, CallBudget
from pipeline.sources.overrides import load_overrides
from pipeline.sources.torvik import COLUMNS, Torvik, parse_daily


class FakeResponse:
    def __init__(self, status=200, content=b"ok"):
        self.status_code, self.content, self.headers = status, content, {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return json.loads(self.content)


class FakeSession:
    def __init__(self, *responses):
        self.responses, self.calls, self.headers = list(responses), 0, {}

    def get(self, *args, **kwargs):
        self.calls += 1
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(base.time, "sleep", lambda seconds: None)


def source(tmp_path, *responses):
    return Source(tmp_path, FakeSession(*responses))


def test_saved_copy_is_reused(tmp_path):
    s = source(tmp_path, FakeResponse())
    s.download("http://x", "a")
    assert s.download("http://x", "a").path.read_bytes() == b"ok"
    assert s.session.calls == 1


def test_retries_then_succeeds(tmp_path):
    s = source(tmp_path, FakeResponse(503), requests.ConnectionError(), FakeResponse())
    assert not s.download("http://x", "a").stale
    assert s.session.calls == 3


def test_permanent_error_is_not_retried(tmp_path):
    s = source(tmp_path, FakeResponse(404))
    with pytest.raises(SourceUnavailable):
        s.download("http://x", "a")
    assert s.session.calls == 1


def test_failed_refresh_keeps_old_copy_and_says_so(tmp_path):
    s = source(tmp_path, FakeResponse(content=b"old"), FakeResponse(404))
    s.download("http://x", "a")
    again = s.download("http://x", "a", max_age_hours=0)
    assert again.stale and again.path.read_bytes() == b"old" and s.stale == ["a"]


def test_bad_content_never_replaces_a_good_copy(tmp_path):
    def must_be_good(body):
        if body != b"good":
            raise ValueError("bad")

    s = source(tmp_path, FakeResponse(content=b"good"), FakeResponse(content=b"<html>oops"))
    s.download("http://x", "a", validate=must_be_good)
    assert s.download("http://x", "a", max_age_hours=0,
                      validate=must_be_good).path.read_bytes() == b"good"


def test_every_attempt_counts_and_the_cap_stops_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("CBBD_API_KEY", "test")
    budget = CallBudget(tmp_path / "calls.json", cap=3)
    session = FakeSession(FakeResponse(503), FakeResponse(content=b"[]"),
                          FakeResponse(content=b"[]"))
    api = CBBD(tmp_path, session, budget=budget)
    api._json("/x", "one.json")  # one failure and one success
    assert budget.used() == 2
    api._json("/x", "two.json")
    with pytest.raises(SourceUnavailable, match="cap of 3"):
        api._json("/x", "three.json")
    assert session.calls == 3


def test_budget_trusts_the_account_when_our_count_was_lost(tmp_path):
    budget = CallBudget(tmp_path / "calls.json", cap=10)
    budget.sync(9)
    budget.sync(4)
    assert budget.used() == 9


def test_missing_key_makes_no_request(tmp_path, monkeypatch):
    monkeypatch.delenv("CBBD_API_KEY", raising=False)
    api = CBBD(tmp_path, FakeSession(), budget=CallBudget(tmp_path / "c.json"))
    with pytest.raises(SourceUnavailable):
        api.teams(2020)
    assert api.budget.used() == 0


def test_windows_cover_the_season_without_gaps():
    found = cbbd.windows(2027)
    assert found[0][0] == datetime(2026, 11, 1, tzinfo=UTC)
    assert found[-1][1].date().isoformat() == "2027-04-15"
    for (_, end), (start, _) in zip(found, found[1:], strict=False):
        assert (start - end).total_seconds() == 1


def torvik_raw(*rows):
    blank = dict.fromkeys(COLUMNS, 0) | {"team": "A", "conf": "X"}
    return pd.DataFrame([blank | r for r in rows])


def test_torvik_rating_is_not_usable_on_its_own_date():
    out = parse_daily(torvik_raw({"date": 20260115, "record": "9-1"}), 2026)
    assert out["as_of"].tolist() == [pd.Timestamp("2026-01-16")]


def test_torvik_next_season_preseason_rows_are_dropped():
    raw = torvik_raw({"date": 20251101, "record": "0-0"}, {"date": 20260406, "record": "30-5"},
                     {"date": 20260407, "record": "0-0"})
    assert parse_daily(raw, 2026)["record"].tolist() == ["0-0", "30-5"]


def test_torvik_reads_the_season_zip(tmp_path):
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("2020.csv", torvik_raw({"date": 20200110, "record": "9-1"}).to_csv(index=False))
    t = Torvik(tmp_path, FakeSession(FakeResponse(content=body.getvalue())))
    assert len(t.load(2020)) == 1


def test_overrides_reject_unknown_status(tmp_path):
    path = tmp_path / "overrides.csv"
    path.write_text("game_date,team,player,status,note,entered_at\n2027-01-02,Duke,A B,Out,,\n")
    assert load_overrides(path)["status"].tolist() == ["out"]
    path.write_text("game_date,team,player,status,note,entered_at\n2027-01-02,Duke,A B,maybe,,\n")
    with pytest.raises(ValueError, match="maybe"):
        load_overrides(path)


def test_committed_overrides_file_is_valid():
    load_overrides()
