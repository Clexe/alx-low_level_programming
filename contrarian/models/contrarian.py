"""The Contrarian Algorithm – compares model probability to market price and fires alerts."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from contrarian.clients.polymarket import MarketOutcome
from contrarian.models.llm_agent import ChaosAnalysis, SentimentAnalysis
from contrarian.models.poisson import MatchProbabilities
from contrarian.utils.kelly import kelly_criterion

logger = logging.getLogger(__name__)


@dataclass
class ContrarianSignal:
    """An actionable trading signal."""

    match_description: str
    bet_outcome: str  # e.g. "Derby County (YES)"
    market_price: float  # in cents / probability
    model_probability: float
    expected_value_pct: float
    kelly_fraction: float
    recommended_bet: float  # half-Kelly
    edge: float

    # Reasons
    reasons: list[str]

    # Meta
    market_url: str = ""
    is_alert: bool = False  # True if meets threshold


class ContrarianAlgorithm:
    """Core logic: compare model output vs market, apply chaos adjustments, fire alerts."""

    def __init__(self, ev_threshold_pct: float = 5.0, bankroll: float = 100.0) -> None:
        self.ev_threshold_pct = ev_threshold_pct
        self.bankroll = bankroll

    def evaluate(
        self,
        match_description: str,
        model_probs: MatchProbabilities,
        underdog_outcome: MarketOutcome,
        chaos: ChaosAnalysis | None = None,
        sentiment: SentimentAnalysis | None = None,
        weather_adverse: bool = False,
        is_fatigued: bool = False,
        fatigue_hours: float = 999,
        is_cup: bool = False,
        squad_rotation_detected: bool = False,
        market_url: str = "",
    ) -> ContrarianSignal:
        """Evaluate a single market opportunity.

        The algorithm:
        1. Start with the Poisson model probability for the underdog.
        2. Apply chaos score adjustment (reduce favorite probability).
        3. Compare adjusted probability to market-implied probability.
        4. Calculate EV and Kelly sizing.
        5. Fire alert if edge > threshold.
        """
        # Step 1: Base probability from Poisson model
        # Determine if underdog is home or away based on market outcome
        underdog_label = underdog_outcome.outcome.lower()
        if "home" in underdog_label or model_probs.home_win < model_probs.away_win:
            true_prob = model_probs.home_win
        else:
            true_prob = model_probs.away_win

        reasons: list[str] = []

        # Step 2: Chaos adjustment
        if chaos and chaos.chaos_score > 0.7:
            adjustment = 0.15  # reduce favorite by 15%, boost underdog
            true_prob = min(true_prob + adjustment, 0.95)
            reasons.append(
                f"Chaos Score: {chaos.chaos_score:.1f} – {chaos.reasoning}"
            )

        # Step 3: Sentiment overbought detection
        if sentiment and sentiment.is_overbought:
            true_prob = min(true_prob + 0.05, 0.95)
            reasons.append(
                f"Public sentiment overbought – {sentiment.reasoning}"
            )

        # Contextual reason labels
        if weather_adverse:
            reasons.append("Weather: Adverse conditions (rain/snow) – favors defense")

        if is_fatigued:
            reasons.append(
                f"Fatigue: Favorite played {fatigue_hours:.0f}hrs ago"
            )

        if is_cup:
            reasons.append("Cup match: Historically higher upset rate")

        if squad_rotation_detected:
            reasons.append("Squad rotation detected: Weakened starting XI")

        # Step 4: Compare to market
        implied_prob = underdog_outcome.implied_prob
        kelly = kelly_criterion(true_prob, implied_prob, self.bankroll)

        ev_pct = kelly["expected_value_pct"]
        edge = kelly["edge"]

        is_alert = ev_pct > self.ev_threshold_pct and edge > 0

        if is_alert:
            logger.info(
                "ALERT: %s | Model=%.1f%% Market=%.1f%% EV=+%.1f%%",
                match_description,
                true_prob * 100,
                implied_prob * 100,
                ev_pct,
            )

        return ContrarianSignal(
            match_description=match_description,
            bet_outcome=underdog_outcome.outcome,
            market_price=underdog_outcome.price,
            model_probability=round(true_prob, 4),
            expected_value_pct=ev_pct,
            kelly_fraction=kelly["kelly_fraction"],
            recommended_bet=kelly["recommended_bet"],
            edge=edge,
            reasons=reasons,
            market_url=market_url,
            is_alert=is_alert,
        )
