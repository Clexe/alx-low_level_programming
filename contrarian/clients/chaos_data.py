"""Chaos Data Fetcher – weather, schedule density, and other unusual detectors."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class WeatherReport:
    """Match-day weather at the venue."""

    condition: str  # "Rain", "Snow", "Clear", etc.
    temperature_c: float
    wind_speed_kmh: float
    humidity_pct: float
    is_adverse: bool  # True if rain/snow/extreme wind

    @property
    def levels_playing_field(self) -> bool:
        """Adverse weather historically helps underdogs."""
        return self.is_adverse


@dataclass
class FatigueReport:
    """Schedule density analysis for a team."""

    team_name: str
    hours_since_last_match: float
    is_fatigued: bool  # < 72 hours
    fatigue_index: float  # normalized 0-1, higher = more fatigued


@dataclass
class MatchImportance:
    """Whether the match matters for the favorite."""

    is_cup: bool
    is_dead_rubber: bool
    favorite_already_champion: bool
    matches_left: int
    motivation_score: float  # 0-1


class ChaosDataClient:
    """Fetch non-linear factors that standard models ignore."""

    def __init__(self, openweathermap_key: str) -> None:
        self.owm_key = openweathermap_key
        self._http = httpx.AsyncClient(timeout=20)

    async def close(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------
    # Weather
    # ------------------------------------------------------------------

    async def get_weather(
        self, lat: float, lon: float
    ) -> WeatherReport:
        """Fetch current weather for match venue coordinates."""
        if not self.owm_key:
            return WeatherReport(
                condition="Unknown",
                temperature_c=0,
                wind_speed_kmh=0,
                humidity_pct=0,
                is_adverse=False,
            )

        url = "https://api.openweathermap.org/data/2.5/weather"
        resp = await self._http.get(
            url,
            params={
                "lat": lat,
                "lon": lon,
                "appid": self.owm_key,
                "units": "metric",
            },
        )
        resp.raise_for_status()
        data = resp.json()

        weather_main = data.get("weather", [{}])[0].get("main", "Clear")
        temp = data.get("main", {}).get("temp", 20.0)
        wind = data.get("wind", {}).get("speed", 0) * 3.6  # m/s -> km/h
        humidity = data.get("main", {}).get("humidity", 50)

        adverse_conditions = {"Rain", "Snow", "Thunderstorm", "Drizzle"}
        is_adverse = weather_main in adverse_conditions or wind > 50

        return WeatherReport(
            condition=weather_main,
            temperature_c=temp,
            wind_speed_kmh=round(wind, 1),
            humidity_pct=humidity,
            is_adverse=is_adverse,
        )

    # ------------------------------------------------------------------
    # Fatigue
    # ------------------------------------------------------------------

    def compute_fatigue(
        self,
        team_name: str,
        last_match_date_iso: str | None,
        current_match_date_iso: str,
    ) -> FatigueReport:
        """Calculate fatigue index based on schedule density."""
        if not last_match_date_iso:
            return FatigueReport(
                team_name=team_name,
                hours_since_last_match=999,
                is_fatigued=False,
                fatigue_index=0.0,
            )

        last_dt = datetime.fromisoformat(
            last_match_date_iso.replace("Z", "+00:00")
        )
        current_dt = datetime.fromisoformat(
            current_match_date_iso.replace("Z", "+00:00")
        )
        delta = current_dt - last_dt
        hours = delta.total_seconds() / 3600

        is_fatigued = hours < 72
        # Normalize: 0 hours -> 1.0 fatigue, 120+ hours -> 0.0
        fatigue_index = max(0.0, min(1.0, 1.0 - (hours / 120.0)))

        return FatigueReport(
            team_name=team_name,
            hours_since_last_match=round(hours, 1),
            is_fatigued=is_fatigued,
            fatigue_index=round(fatigue_index, 3),
        )

    # ------------------------------------------------------------------
    # Match importance
    # ------------------------------------------------------------------

    def assess_importance(
        self,
        is_cup: bool,
        favorite_is_champion: bool,
        matches_left: int,
        favorite_league_position: int,
        total_teams: int = 20,
    ) -> MatchImportance:
        """Determine if the match is a 'dead rubber' for the favorite."""
        is_dead_rubber = False
        motivation = 1.0

        # Dead rubber: champion with nothing to play for
        if favorite_is_champion and matches_left < 3:
            is_dead_rubber = True
            motivation = 0.0

        # Cup games: favorites often don't take them seriously
        if is_cup:
            motivation *= 0.85

        # Mid-table comfort zone
        relegation_line = total_teams - 3
        if (
            not favorite_is_champion
            and favorite_league_position > 4
            and favorite_league_position < relegation_line
        ):
            motivation *= 0.90

        return MatchImportance(
            is_cup=is_cup,
            is_dead_rubber=is_dead_rubber,
            favorite_already_champion=favorite_is_champion,
            matches_left=matches_left,
            motivation_score=round(motivation, 3),
        )
