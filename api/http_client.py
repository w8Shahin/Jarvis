"""
HTTP client foundation for external providers.

Every remote service (weather, geolocation, future news/maps/...) builds on
:class:`HttpClient`, which centralises:

* timeout + retries with exponential backoff,
* a configurable User-Agent,
* structured error translation into :mod:`core.exceptions` types,
* thread-safe response caching.

Keeping the transport here means individual providers stay tiny and focus on
parsing their domain payload — and every outbound request flows through one
auditable chokepoint.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import requests

from ..core.exceptions import (
    ProviderResponseError,
    ProviderUnavailableError,
)
from ..core.logging_setup import get_logger

_LOG = get_logger("HttpClient")

_DEFAULT_TIMEOUT = 8.0
_DEFAULT_RETRIES = 2
_DEFAULT_USER_AGENT = "NEXUS/0.1 (+https://nexus.local)"


class HttpClient:
    """Thin wrapper over :mod:`requests` with retries + typed errors."""

    def __init__(
        self,
        *,
        timeout: float = _DEFAULT_TIMEOUT,
        retries: int = _DEFAULT_RETRIES,
        user_agent: str = _DEFAULT_USER_AGENT,
        cache_ttl: float = 0.0,
    ) -> None:
        self._timeout = max(0.5, timeout)
        self._retries = max(0, retries)
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": user_agent,
                                      "Accept": "application/json"})
        # Optional in-memory response cache (keyed by url) for short-TTL data
        # like geolocation that rarely changes.
        self._cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, Any]] = {}
        self._cache_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_json(self, url: str, *, params: dict[str, Any] | None = None,
                 headers: dict[str, str] | None = None) -> Any:
        """GET *url* and return parsed JSON. Raises typed Provider errors."""
        cache_key = self._cache_key(url, params)
        if self._cache_ttl > 0:
            cached = self._cache_get(cache_key)
            if cached is not None:
                _LOG.debug("HTTP cache hit: {}", url)
                return cached

        payload = self._request("GET", url, params=params, headers=headers)

        if self._cache_ttl > 0:
            self._cache_put(cache_key, payload)
        return payload

    def close(self) -> None:
        self._session.close()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        last_exc: Exception | None = None
        # Exponential backoff: 0.5s, 1.0s, 2.0s ...
        for attempt in range(self._retries + 1):
            try:
                _LOG.debug("HTTP {} {} (attempt {}/{})", method, url,
                           attempt + 1, self._retries + 1)
                resp = self._session.request(
                    method, url, timeout=self._timeout, **kwargs
                )
                resp.raise_for_status()
                # Some endpoints return text/plain labelled JSON; guard parse.
                try:
                    return resp.json()
                except ValueError as exc:
                    raise ProviderResponseError(
                        f"Non-JSON response from {url}",
                        context={"status": resp.status_code, "body": resp.text[:200]},
                    ) from exc
            except requests.Timeout as exc:
                last_exc = exc
                _LOG.warning("HTTP timeout ({}): {}", url, exc)
            except requests.ConnectionError as exc:
                last_exc = exc
                _LOG.warning("HTTP connection error ({}): {}", url, exc)
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                # 4xx is a client error — retrying won't help.
                if 400 <= status < 500 and status != 429:
                    raise ProviderResponseError(
                        f"HTTP {status} from {url}",
                        context={"status": status},
                    ) from exc
                last_exc = exc
                _LOG.warning("HTTP {} error ({}): {}", status, url, exc)
            except requests.RequestException as exc:
                last_exc = exc
                _LOG.warning("HTTP request error ({}): {}", url, exc)

            if attempt < self._retries:
                time.sleep(0.5 * (2 ** attempt))

        raise ProviderUnavailableError(
            f"Provider unreachable after {self._retries + 1} attempts: {url}",
            context={"url": url, "last_error": str(last_exc)},
        ) from last_exc

    @staticmethod
    def _cache_key(url: str, params: dict[str, Any] | None) -> str:
        if not params:
            return url
        return url + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))

    def _cache_get(self, key: str) -> Any:
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            ts, value = entry
            if time.time() - ts > self._cache_ttl:
                self._cache.pop(key, None)
                return None
            return value

    def _cache_put(self, key: str, value: Any) -> None:
        with self._cache_lock:
            self._cache[key] = (time.time(), value)


__all__ = ["HttpClient"]
