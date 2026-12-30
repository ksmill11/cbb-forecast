"""Shared download behaviour: caching, retries, polite pacing and stale fallback."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import requests

from pipeline import config

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceUnavailable(RuntimeError):
    """A source could not be read and there is no saved copy to fall back on."""


@dataclass(frozen=True)
class Fetched:
    path: Path
    fetched_at: datetime
    stale: bool = False  # True when the refresh failed and this is the older saved copy


class Source:
    """Base class for every data source.

    Subclasses set `name` and `min_interval` (seconds between requests) and call `download`.
    """

    name = "source"
    min_interval = 1.0
    retries = 4
    timeout = 90

    def __init__(self, raw_dir: Path | None = None, session: requests.Session | None = None):
        self.dir = (raw_dir or config.RAW) / self.name
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = config.USER_AGENT
        self._last_request = 0.0
        self._lock = threading.Lock()
        self.stale: list[str] = []

    # Hooks for subclasses -------------------------------------------------
    def headers(self) -> dict[str, str]:
        return {}

    def before_request(self) -> None:
        """Called before every attempt, retries included."""

    # Public ---------------------------------------------------------------
    def download(
        self,
        url: str,
        filename: str,
        *,
        params: dict | None = None,
        max_age_hours: float | None = None,
        validate: Callable[[bytes], None] | None = None,
        post: dict | None = None,
    ) -> Fetched:
        """Return a local copy of `url`.

        `max_age_hours=None` means a saved copy never expires (finished seasons).
        `post` sends a JSON body, for sources whose public pages ask that way.
        `validate` should raise ValueError if the content is not what we expect.
        """
        path = self.dir / filename
        meta_path = path.with_name(path.name + ".meta.json")
        saved = self._saved(path, meta_path)
        if saved and (max_age_hours is None or self._age_hours(saved) < max_age_hours):
            return saved

        try:
            body, response_headers = self._get(url, params, post)
            if validate:
                validate(body)
        except (requests.RequestException, ValueError, SourceUnavailable) as error:
            if saved:
                log.warning("%s: refresh failed (%s); using copy from %s", self.name, error,
                            saved.fetched_at.isoformat())
                self.stale.append(filename)
                return Fetched(saved.path, saved.fetched_at, stale=True)
            raise SourceUnavailable(f"{self.name}: {url}: {error}") from error

        fetched_at = datetime.now(UTC)
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, body)
        _atomic_write(meta_path, json.dumps({
            "url": url,
            "params": params or {},
            "fetched_at": fetched_at.isoformat(),
            "last_modified": response_headers.get("Last-Modified"),
            "sha256": hashlib.sha256(body).hexdigest(),
        }, indent=1).encode())
        return Fetched(path, fetched_at)

    # Internals ------------------------------------------------------------
    def _saved(self, path: Path, meta_path: Path) -> Fetched | None:
        if not (path.exists() and meta_path.exists()):
            return None
        meta = json.loads(meta_path.read_text())
        return Fetched(path, datetime.fromisoformat(meta["fetched_at"]))

    @staticmethod
    def _age_hours(saved: Fetched) -> float:
        return (datetime.now(UTC) - saved.fetched_at).total_seconds() / 3600

    def _pace(self) -> None:
        with self._lock:
            wait = self._last_request + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

    def _get(self, url: str, params: dict | None, post: dict | None = None) -> tuple[bytes, dict]:
        last: Exception | None = None
        for attempt in range(self.retries):
            if attempt:
                time.sleep(2**attempt)
            self._pace()
            self.before_request()
            try:
                send = self.session.post if post is not None else self.session.get
                body = {"json": post} if post is not None else {}
                response = send(url, params=params, headers=self.headers(),
                                timeout=self.timeout, **body)
            except requests.RequestException as error:
                last = error
                continue
            if response.status_code in RETRY_STATUS:
                last = requests.HTTPError(f"HTTP {response.status_code}")
                continue
            response.raise_for_status()
            return response.content, dict(response.headers)
        raise last or SourceUnavailable("no attempts made")


def _atomic_write(path: Path, body: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(body)
    os.replace(temporary, path)
