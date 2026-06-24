"""
Weather provider backed by the free Open-Meteo API.

Open-Meteo requires no API key and exposes a clean REST surface:

* Forecast:   https://api.open-meteo.com/v1/forecast
* Geocoding:  https://geocoding-api.open-meteo.com/v1/search

We publish a :class:`WeatherSnapshot` dataclass on the ``weather.update`` topic
so widgets can render current conditions without knowing the wire format.

WMO weather codes (used by Open-Meteo) are mapped to human labels + icon keys
in :data:`WEATHER_CODES`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..core.events import Event, EventBus
from ..core.exceptions import ProviderResponseError
from ..core.logging_setup import get_logger
from .geolocation import GeolocationProvider, Location
from .http_client import HttpClient

_LOG = get_logger("Weather")

_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class WeatherSnapshot:
    temperature_c: float
    apparent_c: float
    humidity: float            # 0..100
    wind_kmh: float
    code: int                  # WMO code
    label: str                 # human readable
    icon: str                  # widget icon key
    is_day: bool
    city: str
    latitude: float
    longitude: float
    fetched_at: float

    @property
    def temperature_f(self) -> float:
        return round(self.temperature_c * 9 / 5 + 32, 1)

    def as_dict(self) -> dict:
        return {
            "temperature_c": self.temperature_c,
            "apparent_c": self.apparent_c,
            "humidity": self.humidity,
            "wind_kmh": self.wind_kmh,
            "code": self.code, "label": self.label, "icon": self.icon,
            "is_day": self.is_day, "city": self.city,
        }


# WMO weather interpretation codes -> (label, icon key)
WEATHER_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "sun"),
    1: ("Mainly clear", "sun"),
    2: ("Partly cloudy", "cloud-sun"),
    3: ("Overcast", "cloud"),
    45: ("Fog", "fog"),
    48: ("Rime fog", "fog"),
    51: ("Light drizzle", "drizzle"),
    53: ("Drizzle", "drizzle"),
    55: ("Heavy drizzle", "drizzle"),
    56: ("Freezing drizzle", "drizzle"),
    57: ("Freezing drizzle", "drizzle"),
    61: ("Light rain", "rain"),
    63: ("Rain", "rain"),
    65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"),
    67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy snow", "snow"),
    77: ("Snow grains", "snow"),
    80: ("Rain showers", "rain"),
    81: ("Rain showers", "rain"),
    82: ("Violent rain showers", "rain"),
    85: ("Snow showers", "snow"),
    86: ("Heavy snow showers", "snow"),
    95: ("Thunderstorm", "storm"),
    96: ("Thunderstorm w/ hail", "storm"),
    99: ("Thunderstorm w/ hail", "storm"),
}


def interpret_code(code: int) -> tuple[str, str]:
    return WEATHER_CODES.get(code, ("Unknown", "unknown"))


class WeatherProvider:
    """Fetches current weather on a schedule and publishes snapshots."""

    def __init__(
        self,
        http: HttpClient,
        geo: GeolocationProvider,
        event_bus: EventBus | None = None,
        *,
        units: str = "metric",
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> None:
        self._http = http
        self._geo = geo
        self._bus = event_bus
        self._units = units
        self._fixed_lat = latitude
        self._fixed_lon = longitude
        self._last: WeatherSnapshot | None = None

    # ------------------------------------------------------------------

    def _resolve_location(self) -> Location:
        if self._fixed_lat is not None and self._fixed_lon is not None:
            return Location(self._fixed_lat, self._fixed_lon)
        return self._geo.locate()

    def fetch(self) -> WeatherSnapshot:
        """Perform a single weather fetch and publish it."""
        loc = self._resolve_location()
        temp_unit = "fahrenheit" if self._units == "imperial" else "celsius"
        wind_unit = "mph" if self._units == "imperial" else "kmh"
        params = {
            "latitude": loc.latitude,
            "longitude": loc.longitude,
            "current": (
                "temperature_2m,relative_humidity_2m,apparent_temperature,"
                "is_day,weather_code,wind_speed_10m"
            ),
            "temperature_unit": temp_unit,
            "wind_speed_unit": wind_unit,
            "timezone": "auto",
        }
        data = self._http.get_json(_FORECAST_URL, params=params)
        current = data.get("current")
        if not current:
            raise ProviderResponseError("Weather response missing 'current'",
                                        context={"response": data})

        code = int(current.get("weather_code", -1))
        label, icon = interpret_code(code)
        temp = float(current.get("temperature_2m", 0.0))
        snap = WeatherSnapshot(
            temperature_c=round(temp, 1) if self._units == "metric" else round((temp - 32) * 5 / 9, 1),
            apparent_c=float(current.get("apparent_temperature", temp)),
            humidity=float(current.get("relative_humidity_2m", 0.0)),
            wind_kmh=float(current.get("wind_speed_10m", 0.0)),
            code=code,
            label=label,
            icon=icon,
            is_day=bool(current.get("is_day", 1)),
            city=loc.city or "Current location",
            latitude=loc.latitude,
            longitude=loc.longitude,
            fetched_at=time.time(),
        )
        # Normalise apparent temperature to celsius for storage.
        if self._units == "imperial":
            snap = WeatherSnapshot(
                temperature_c=round((temp - 32) * 5 / 9, 1),
                apparent_c=round((snap.apparent_c - 32) * 5 / 9, 1),
                humidity=snap.humidity, wind_kmh=round(snap.wind_kmh * 1.609, 1),
                code=snap.code, label=snap.label, icon=snap.icon,
                is_day=snap.is_day, city=snap.city,
                latitude=snap.latitude, longitude=snap.longitude,
                fetched_at=snap.fetched_at,
            )
        self._last = snap
        _LOG.info("Weather: {}°C {} in {}", snap.temperature_c, snap.label, snap.city)
        if self._bus is not None:
            self._bus.publish(Event(topic="weather.update", payload=snap, source="Weather"))
        return snap

    @property
    def last(self) -> WeatherSnapshot | None:
        return self._last


__all__ = ["WeatherSnapshot", "WeatherProvider", "WEATHER_CODES", "interpret_code"]
