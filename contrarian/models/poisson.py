"""Poisson-based expected goals model for match outcome probabilities."""

from __future__ import annotations

import math
from dataclasses import dataclass

from contrarian.features.engineering import MatchFeatures


@dataclass
class MatchProbabilities:
    """Probability distribution for match outcomes."""

    home_win: float
    draw: float
    away_win: float
    home_xg: float
    away_xg: float

    @property
    def favorite_prob(self) -> float:
        return max(self.home_win, self.away_win)

    @property
    def underdog_prob(self) -> float:
        return min(self.home_win, self.away_win)


class PoissonGoalModel:
    """Calculate match outcome probabilities using Poisson distribution.

    The model estimates expected goals (xG) for each team based on
    their attacking strength, the opponent's defensive weakness,
    and league averages. It then uses a Poisson distribution to
    generate a probability matrix for all scorelines.
    """

    LEAGUE_AVG_GOALS = 1.35  # average goals per team per match

    def __init__(self, max_goals: int = 6) -> None:
        self.max_goals = max_goals

    @staticmethod
    def _poisson_pmf(k: int, lam: float) -> float:
        """Probability mass function for Poisson distribution."""
        if lam <= 0:
            return 1.0 if k == 0 else 0.0
        return (lam**k * math.exp(-lam)) / math.factorial(k)

    def _expected_goals(self, features: MatchFeatures) -> tuple[float, float]:
        """Calculate adjusted xG for home and away teams."""
        avg = self.LEAGUE_AVG_GOALS

        # Attack strength = team's avg goals scored / league avg
        home_attack = features.home_avg_goals_scored / max(avg, 0.01)
        away_attack = features.away_avg_goals_scored / max(avg, 0.01)

        # Defense weakness = team's avg goals conceded / league avg
        home_def_weakness = features.home_avg_goals_conceded / max(avg, 0.01)
        away_def_weakness = features.away_avg_goals_conceded / max(avg, 0.01)

        # xG = attack_strength * opponent_def_weakness * league_avg
        home_xg = home_attack * away_def_weakness * avg
        away_xg = away_attack * home_def_weakness * avg

        # Home advantage adjustment (+10%)
        home_xg *= 1.10

        # --- Apply chaos adjustments ---

        # Fatigue penalty: reduce xG for fatigued team
        if features.f_fatigue_index_home > 0.4:
            home_xg *= 1.0 - (features.f_fatigue_index_home * 0.15)
        if features.f_fatigue_index_away > 0.4:
            away_xg *= 1.0 - (features.f_fatigue_index_away * 0.15)

        # Squad rotation penalty
        if features.f_squad_rotation_home < 0.80:
            home_xg *= features.f_squad_rotation_home
        if features.f_squad_rotation_away < 0.80:
            away_xg *= features.f_squad_rotation_away

        # Weather: adverse weather reduces attacking output for both teams
        # but relatively helps the underdog (narrower xG gap)
        if features.f_weather_adverse:
            home_xg *= 0.85
            away_xg *= 0.90  # slightly less penalty for underdog (defensive play)

        # Dead rubber: favorite produces less
        if features.f_is_dead_rubber:
            if features.f_home_is_champion:
                home_xg *= features.f_dead_rubber_penalty
            else:
                away_xg *= features.f_dead_rubber_penalty

        return max(home_xg, 0.1), max(away_xg, 0.1)

    def predict(self, features: MatchFeatures) -> MatchProbabilities:
        """Generate match outcome probabilities from features."""
        home_xg, away_xg = self._expected_goals(features)

        home_win = 0.0
        draw = 0.0
        away_win = 0.0

        for h_goals in range(self.max_goals + 1):
            for a_goals in range(self.max_goals + 1):
                p = self._poisson_pmf(h_goals, home_xg) * self._poisson_pmf(
                    a_goals, away_xg
                )
                if h_goals > a_goals:
                    home_win += p
                elif h_goals < a_goals:
                    away_win += p
                else:
                    draw += p

        # Apply cup upset boost to underdog
        if features.f_cup_upset_boost > 1.0:
            underdog_is_away = features.f_home_is_champion or True  # simplification
            if underdog_is_away:
                away_win *= features.f_cup_upset_boost
            else:
                home_win *= features.f_cup_upset_boost

        # Apply new manager bounce
        if features.f_new_manager_bounce > 0:
            # Assume underdog is away team for bounce
            away_win += features.f_new_manager_bounce

        # Re-normalize
        total = home_win + draw + away_win
        if total > 0:
            home_win /= total
            draw /= total
            away_win /= total

        return MatchProbabilities(
            home_win=round(home_win, 4),
            draw=round(draw, 4),
            away_win=round(away_win, 4),
            home_xg=round(home_xg, 2),
            away_xg=round(away_xg, 2),
        )
