"""Sports data client wrapping API-Football (api-sports.io)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class TeamStats:
    """Aggregated team statistics for feature engineering."""

    team_id: int
    team_name: str
    league_position: int = 0
    points: int = 0
    goals_scored: int = 0
    goals_conceded: int = 0
    matches_played: int = 0
    form: str = ""  # e.g. "WWLDW"
    avg_goals_scored: float = 0.0
    avg_goals_conceded: float = 0.0
    is_relegated_zone: bool = False
    is_champion: bool = False


@dataclass
class FixtureInfo:
    """Upcoming or recent fixture."""

    fixture_id: int
    home_team: str
    away_team: str
    home_team_id: int
    away_team_id: int
    date: str
    league_name: str
    league_round: str
    venue_city: str = ""
    venue_lat: float | None = None
    venue_lon: float | None = None
    is_cup: bool = False


@dataclass
class H2HRecord:
    """Head-to-head summary."""

    total_matches: int = 0
    home_wins: int = 0
    away_wins: int = 0
    draws: int = 0


@dataclass
class SquadStatus:
    """Injuries and suspensions."""

    team_id: int
    missing_players: list[dict] = field(default_factory=list)
    total_missing: int = 0
    estimated_xi_value_ratio: float = 1.0  # vs season average


class SportsDataClient:
    """Client for API-Football v3."""

    def __init__(self, api_key: str, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = httpx.AsyncClient(
            timeout=30,
            headers={"x-apisports-key": api_key},
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def _get(self, endpoint: str, params: dict | None = None) -> Any:
        url = f"{self.base_url}/{endpoint}"
        resp = await self._http.get(url, params=params or {})
        resp.raise_for_status()
        body = resp.json()
        return body.get("response", body)

    # ------------------------------------------------------------------
    # Fixtures
    # ------------------------------------------------------------------

    async def get_upcoming_fixtures(
        self, league_id: int, season: int, next_n: int = 10
    ) -> list[FixtureInfo]:
        data = await self._get(
            "fixtures",
            {"league": league_id, "season": season, "next": next_n},
        )
        fixtures: list[FixtureInfo] = []
        for item in data:
            fix = item.get("fixture", {})
            teams = item.get("teams", {})
            league = item.get("league", {})
            venue = fix.get("venue", {})
            league_name = league.get("name", "")
            is_cup = "cup" in league_name.lower() or league.get("type") == "Cup"
            fixtures.append(
                FixtureInfo(
                    fixture_id=fix.get("id", 0),
                    home_team=teams.get("home", {}).get("name", ""),
                    away_team=teams.get("away", {}).get("name", ""),
                    home_team_id=teams.get("home", {}).get("id", 0),
                    away_team_id=teams.get("away", {}).get("id", 0),
                    date=fix.get("date", ""),
                    league_name=league_name,
                    league_round=league.get("round", ""),
                    venue_city=venue.get("city", ""),
                    is_cup=is_cup,
                )
            )
        return fixtures

    async def get_fixture_by_id(self, fixture_id: int) -> FixtureInfo | None:
        data = await self._get("fixtures", {"id": fixture_id})
        if not data:
            return None
        item = data[0]
        fix = item.get("fixture", {})
        teams = item.get("teams", {})
        league = item.get("league", {})
        venue = fix.get("venue", {})
        league_name = league.get("name", "")
        return FixtureInfo(
            fixture_id=fix.get("id", 0),
            home_team=teams.get("home", {}).get("name", ""),
            away_team=teams.get("away", {}).get("name", ""),
            home_team_id=teams.get("home", {}).get("id", 0),
            away_team_id=teams.get("away", {}).get("id", 0),
            date=fix.get("date", ""),
            league_name=league_name,
            league_round=league.get("round", ""),
            venue_city=venue.get("city", ""),
            venue_lat=venue.get("lat"),
            venue_lon=venue.get("lon"),
            is_cup="cup" in league_name.lower() or league.get("type") == "Cup",
        )

    # ------------------------------------------------------------------
    # Team standings / stats
    # ------------------------------------------------------------------

    async def get_standings(
        self, league_id: int, season: int
    ) -> list[TeamStats]:
        data = await self._get(
            "standings", {"league": league_id, "season": season}
        )
        results: list[TeamStats] = []
        if not data:
            return results
        standings = data[0].get("league", {}).get("standings", [[]])[0]
        total_teams = len(standings)
        for entry in standings:
            team = entry.get("team", {})
            all_stats = entry.get("all", {})
            pos = entry.get("rank", 0)
            results.append(
                TeamStats(
                    team_id=team.get("id", 0),
                    team_name=team.get("name", ""),
                    league_position=pos,
                    points=entry.get("points", 0),
                    goals_scored=all_stats.get("goals", {}).get("for", 0),
                    goals_conceded=all_stats.get("goals", {}).get("against", 0),
                    matches_played=all_stats.get("played", 0),
                    form=entry.get("form", ""),
                    avg_goals_scored=(
                        all_stats.get("goals", {}).get("for", 0)
                        / max(all_stats.get("played", 1), 1)
                    ),
                    avg_goals_conceded=(
                        all_stats.get("goals", {}).get("against", 0)
                        / max(all_stats.get("played", 1), 1)
                    ),
                    is_relegated_zone=pos > total_teams - 3,
                    is_champion=(pos == 1),
                )
            )
        return results

    # ------------------------------------------------------------------
    # Head-to-head
    # ------------------------------------------------------------------

    async def get_h2h(self, team1_id: int, team2_id: int) -> H2HRecord:
        data = await self._get(
            "fixtures/headtohead",
            {"h2h": f"{team1_id}-{team2_id}", "last": 10},
        )
        record = H2HRecord(total_matches=len(data))
        for match in data:
            teams = match.get("teams", {})
            home = teams.get("home", {})
            away = teams.get("away", {})
            if home.get("winner"):
                record.home_wins += 1
            elif away.get("winner"):
                record.away_wins += 1
            else:
                record.draws += 1
        return record

    # ------------------------------------------------------------------
    # Injuries / squad status
    # ------------------------------------------------------------------

    async def get_injuries(
        self, fixture_id: int, team_id: int
    ) -> SquadStatus:
        data = await self._get(
            "injuries", {"fixture": fixture_id}
        )
        missing = [
            {
                "name": item.get("player", {}).get("name", ""),
                "reason": item.get("player", {}).get("reason", ""),
                "type": item.get("player", {}).get("type", ""),
            }
            for item in data
            if item.get("team", {}).get("id") == team_id
        ]
        return SquadStatus(
            team_id=team_id,
            missing_players=missing,
            total_missing=len(missing),
        )

    # ------------------------------------------------------------------
    # Recent fixtures (for fatigue calculation)
    # ------------------------------------------------------------------

    async def get_last_fixture_date(
        self, team_id: int
    ) -> str | None:
        data = await self._get(
            "fixtures", {"team": team_id, "last": 1}
        )
        if data:
            return data[0].get("fixture", {}).get("date")
        return None
