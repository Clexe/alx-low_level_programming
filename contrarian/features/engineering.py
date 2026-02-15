"""Feature Engineering – transform raw data into signals for the prediction model."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from contrarian.clients.chaos_data import (
    FatigueReport,
    MatchImportance,
    WeatherReport,
)
from contrarian.clients.sports_data import SquadStatus, TeamStats

logger = logging.getLogger(__name__)


@dataclass
class MatchFeatures:
    """Engineered features for a single match."""

    # Identifiers
    home_team: str
    away_team: str

    # Base stats
    home_avg_goals_scored: float
    home_avg_goals_conceded: float
    away_avg_goals_scored: float
    away_avg_goals_conceded: float

    # Engineered signals
    f_fatigue_index_home: float  # 0-1 higher = more fatigued
    f_fatigue_index_away: float
    f_motivation_gap: float  # positive = underdog more motivated
    f_squad_rotation_home: float  # ratio of current XI value to avg
    f_squad_rotation_away: float
    f_weather_adverse: bool
    f_is_cup: bool
    f_is_dead_rubber: bool
    f_home_is_champion: bool
    f_away_in_relegation: bool

    # Contrarian rule signals
    f_cup_upset_boost: float  # multiplier, default 1.0
    f_new_manager_bounce: float  # additive probability boost
    f_dead_rubber_penalty: float  # multiplicative penalty to favorite

    # Sentiment (filled later by LLM agent)
    f_public_sentiment_home: float = 0.5
    f_public_sentiment_away: float = 0.5


class FeatureEngineer:
    """Transforms raw data sources into MatchFeatures."""

    # ------------------------------------------------------------------
    # Cup upset rule
    # ------------------------------------------------------------------

    @staticmethod
    def cup_upset_multiplier(
        is_cup: bool,
        favorite_division: int,
        underdog_division: int,
    ) -> float:
        """Apply 1.25x boost if it's a cup game with cross-division matchup."""
        if is_cup and favorite_division < underdog_division:
            return 1.25
        return 1.0

    # ------------------------------------------------------------------
    # New manager bounce
    # ------------------------------------------------------------------

    @staticmethod
    def new_manager_bounce(manager_games: int | None) -> float:
        """Return probability boost if manager has fewer than 3 games."""
        if manager_games is not None and manager_games < 3:
            return 0.10  # +10% probability boost
        return 0.0

    # ------------------------------------------------------------------
    # Dead rubber detector
    # ------------------------------------------------------------------

    @staticmethod
    def dead_rubber_penalty(
        is_champion: bool, matches_left: int
    ) -> float:
        """Returns a multiplier (0.0 - 1.0) for favorite motivation."""
        if is_champion and matches_left < 3:
            return 0.0  # zero motivation
        return 1.0

    # ------------------------------------------------------------------
    # Motivation gap
    # ------------------------------------------------------------------

    @staticmethod
    def motivation_gap(
        home_stats: TeamStats, away_stats: TeamStats
    ) -> float:
        """Positive value means the away team (potential underdog) is more desperate."""
        home_desperation = 0.0
        away_desperation = 0.0

        if home_stats.is_relegated_zone:
            home_desperation = 1.0
        if away_stats.is_relegated_zone:
            away_desperation = 1.0

        # Mid-table teams have low desperation
        if not home_stats.is_relegated_zone and not home_stats.is_champion:
            home_desperation = 0.3
        if not away_stats.is_relegated_zone and not away_stats.is_champion:
            away_desperation = 0.3

        return round(away_desperation - home_desperation, 2)

    # ------------------------------------------------------------------
    # Public sentiment bias detector
    # ------------------------------------------------------------------

    @staticmethod
    def sentiment_overbought(
        sentiment_score: float, actual_form_ratio: float
    ) -> bool:
        """If crowd sentiment is euphoric (>0.9) but form is average, market is overbought."""
        return sentiment_score > 0.9 and actual_form_ratio < 0.6

    # ------------------------------------------------------------------
    # Build full feature set
    # ------------------------------------------------------------------

    def build_features(
        self,
        home_stats: TeamStats,
        away_stats: TeamStats,
        home_fatigue: FatigueReport,
        away_fatigue: FatigueReport,
        weather: WeatherReport,
        importance: MatchImportance,
        home_squad: SquadStatus,
        away_squad: SquadStatus,
        is_cup: bool = False,
        home_division: int = 1,
        away_division: int = 1,
        underdog_manager_games: int | None = None,
    ) -> MatchFeatures:
        """Assemble all engineered features for a match."""
        # Determine who the favorite is (lower league position = better)
        home_is_favorite = home_stats.league_position < away_stats.league_position
        fav_division = home_division if home_is_favorite else away_division
        und_division = away_division if home_is_favorite else home_division

        cup_boost = self.cup_upset_multiplier(is_cup, fav_division, und_division)
        manager_bounce = self.new_manager_bounce(underdog_manager_games)
        dead_rubber = self.dead_rubber_penalty(
            home_stats.is_champion if home_is_favorite else away_stats.is_champion,
            importance.matches_left,
        )

        return MatchFeatures(
            home_team=home_stats.team_name,
            away_team=away_stats.team_name,
            home_avg_goals_scored=home_stats.avg_goals_scored,
            home_avg_goals_conceded=home_stats.avg_goals_conceded,
            away_avg_goals_scored=away_stats.avg_goals_scored,
            away_avg_goals_conceded=away_stats.avg_goals_conceded,
            f_fatigue_index_home=home_fatigue.fatigue_index,
            f_fatigue_index_away=away_fatigue.fatigue_index,
            f_motivation_gap=self.motivation_gap(home_stats, away_stats),
            f_squad_rotation_home=home_squad.estimated_xi_value_ratio,
            f_squad_rotation_away=away_squad.estimated_xi_value_ratio,
            f_weather_adverse=weather.is_adverse,
            f_is_cup=is_cup,
            f_is_dead_rubber=importance.is_dead_rubber,
            f_home_is_champion=home_stats.is_champion,
            f_away_in_relegation=away_stats.is_relegated_zone,
            f_cup_upset_boost=cup_boost,
            f_new_manager_bounce=manager_bounce,
            f_dead_rubber_penalty=dead_rubber,
        )
