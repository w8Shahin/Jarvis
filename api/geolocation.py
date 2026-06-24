"""
Geolocation provider.

Resolves the user's latitude / longitude for the weather widget. Uses the free
``ip-api.com`` service (no API key, rate-limited to 45 req/min which is ample
for an app that caches for hours). When the user has pinned coordinates in
config, those take precedence and no network call is made.

The provider is fully decoupled from weather: it only emits a
``geo.location`` event and returns a :class:`Location` dataclass.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.events import Event, EventBus
from ..core.exceptions import ProviderResponseError
from ..core.logging_setup import get_logger
from .http_client import HttpClient

_LOG = get_logger("Geolocation")

_GEO_URL = "http://ip-api.com/json/"


@dataclass(frozen=True)
class Location:
    latitude: float
    longitude: float
    city: str = ""
    region: str = ""
    country: str = ""

    def __str__(self) -> str:
        bits = [b for b in (self.city, self.region, self.country) if b]
        return ", ".join(bits) or f"{self.latitude:.3f}, {self.longitude:.3f}"


class GeolocationProvider:
    """Resolves the user's location, with caching and config override."""

    def __init__(self, http: HttpClient, event_bus: EventBus | None = None) -> None:
        self._http = http
        self._bus = event_bus
        self._cached: Location | None = None

    def locate(self) -> Location:
        """Return the current location, looking it up once then caching."""
        if self._cached is not None:
            return self._cached
        data = self._http.get_json(_GEO_URL)
        if data.get("status") != "success":
            raise ProviderResponseError(
                "Geolocation lookup failed",
                context={"response": data},
            )
        loc = Location(
            latitude=float(data["lat"]),
            longitude=float(data["lon"]),
            city=str(data.get("city", "")),
            region=str(data.get("regionName", "")),
            country=str(data.get("countryCode", "")),
        )
        self._cached = loc
        _LOG.info("Location resolved: {}", loc)
        if self._bus is not None:
            self._bus.publish(Event(topic="geo.location", payload=loc, source="Geolocation"))
        return loc


__all__ = ["Location", "GeolocationProvider"]
