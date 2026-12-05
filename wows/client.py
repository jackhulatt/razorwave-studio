"""A small Wargaming API client: application_id, pacing, retries and pagination.

Wargaming answers HTTP 200 with {"status": "error", "error": {...}} for most failures, so errors are
read from the body. REQUEST_LIMIT_EXCEEDED and SOURCE_NOT_AVAILABLE are worth retrying; the rest aren't.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from typing import Any

log = logging.getLogger(__name__)

RETRYABLE = {"REQUEST_LIMIT_EXCEEDED", "SOURCE_NOT_AVAILABLE"}
PAGE_LIMIT = 100  # encyclopedia/ships caps `limit` at 100


class WGError(RuntimeError):
    def __init__(self, method: str, error: dict):
        self.code = error.get("code")
        self.message = error.get("message", "")
        super().__init__(f"{method}: {self.code} {self.message} (field={error.get('field')})")


def _http_get_json(url: str, timeout: float = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "razorwave-studio"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class WGClient:
    def __init__(self, application_id: str, base_url: str, *,
                 fetch: Callable[[str], dict] = _http_get_json,
                 min_interval: float = 0.12, retries: int = 4, backoff: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep):
        if not application_id:
            raise ValueError("No Wargaming application_id: set WG_APPLICATION_ID (or WG_API_KEY) in .env")
        self.application_id = application_id
        self.base_url = base_url.rstrip("/") + "/"
        self._fetch = fetch
        self._min_interval = min_interval  # ~8 req/s, under Wargaming's per-app limit
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep
        self._last = 0.0

    def _url(self, method: str, params: dict[str, Any]) -> str:
        q = {"application_id": self.application_id}
        for k, v in params.items():
            if v is None:
                continue
            q[k] = ",".join(map(str, v)) if isinstance(v, list | tuple) else v
        return f"{self.base_url}{method.strip('/')}/?{urllib.parse.urlencode(q)}"

    def _pace(self) -> None:
        wait = self._min_interval - (time.monotonic() - self._last)
        if wait > 0:
            self._sleep(wait)
        self._last = time.monotonic()

    def call(self, method: str, **params: Any) -> dict:
        """Return the full response body ({status, meta, data}) for one request."""
        url = self._url(method, params)
        for attempt in range(self._retries + 1):
            self._pace()
            try:
                body = self._fetch(url)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                if attempt == self._retries:
                    raise
                log.warning("%s: network error %s, retrying", method, exc)
                self._sleep(self._backoff * 2**attempt)
                continue
            if body.get("status") == "ok":
                return body
            err = body.get("error") or {}
            if err.get("message") in RETRYABLE and attempt < self._retries:
                log.warning("%s: %s, retrying", method, err.get("message"))
                self._sleep(self._backoff * 2**attempt)
                continue
            raise WGError(method, err)
        raise AssertionError("unreachable")

    def get(self, method: str, **params: Any) -> Any:
        return self.call(method, **params)["data"]

    def paginate(self, method: str, **params: Any) -> Iterator[dict]:
        """Yield each page's `data` dict for page-numbered methods (e.g. encyclopedia/ships)."""
        limit = params.pop("limit", PAGE_LIMIT)
        page = 1
        while True:
            body = self.call(method, page_no=page, limit=limit, **params)
            yield body.get("data") or {}
            total = (body.get("meta") or {}).get("page_total") or 1
            if page >= total:
                return
            page += 1
