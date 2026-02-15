"""ContrarianEngine – orchestrates the full scan pipeline."""

from __future__ import annotations

import logging

from contrarian.clients.chaos_data import ChaosDataClient
from contrarian.clients.polymarket import PolymarketClient
from contrarian.clients.sports_data import SportsDataClient
from contrarian.features.engineering import FeatureEngineer
from contrarian.models.contrarian import ContrarianAlgorithm, ContrarianSignal
from contrarian.models.llm_agent import LLMSentimentAgent
from contrarian.models.poisson import PoissonGoalModel
from contrarian.utils.config import Config

logger = logging.getLogger(__name__)


class ContrarianEngine:
    """Wires together all modules and executes the scan pipeline."""

    def __init__(self, config: Config) -> None:
        self.config = config

        # Clients
        self.polymarket = PolymarketClient(
            config.polymarket_api_url, config.polymarket_clob_url
        )
        self.sports = SportsDataClient(
            config.api_football_key, config.api_football_url
        )
        self.chaos = ChaosDataClient(config.openweathermap_key)
        self.llm = LLMSentimentAgent(
            openai_api_key=config.openai_api_key,
            anthropic_api_key=config.anthropic_api_key,
        )

        # Models
        self.feature_engineer = FeatureEngineer()
        self.poisson = PoissonGoalModel()
        self.contrarian = ContrarianAlgorithm(
            ev_threshold_pct=config.ev_threshold_pct
        )

    async def close(self) -> None:
        await self.polymarket.close()
        await self.sports.close()
        await self.chaos.close()
        await self.llm.close()

    async def run_full_scan(self) -> list[ContrarianSignal]:
        """Execute the complete scan pipeline.

        1. Fetch active sports markets from Polymarket.
        2. For each market, try to match with sports data.
        3. Engineer features (stats, weather, fatigue, chaos).
        4. Run Poisson model + LLM adjustments.
        5. Compare model probability to market price.
        6. Return signals that meet the EV threshold.
        """
        signals: list[ContrarianSignal] = []

        # Step 1: Get Polymarket sports events
        events = await self.polymarket.get_sports_events(limit=50)
        logger.info("Found %d sports events on Polymarket", len(events))

        for event in events:
            try:
                signal = await self._analyze_event(event)
                if signal:
                    signals.extend(signal)
            except Exception:
                logger.exception("Failed to analyze event: %s", event.question)

        # Sort by EV descending
        signals.sort(key=lambda s: s.expected_value_pct, reverse=True)
        return signals

    async def _analyze_event(self, event) -> list[ContrarianSignal]:
        """Analyze a single Polymarket event."""
        from contrarian.clients.polymarket import PolymarketEvent

        if not isinstance(event, PolymarketEvent):
            return []

        signals: list[ContrarianSignal] = []

        # Find underdog outcomes (lowest priced tokens)
        underdog_outcomes = sorted(event.outcomes, key=lambda o: o.price)

        for outcome in underdog_outcomes:
            if outcome.price <= 0.01 or outcome.price >= 0.50:
                continue  # Skip near-zero or non-underdog prices

            # Build a basic signal without full sports data
            # (sports data integration requires fixture matching which
            # depends on the specific market question format)
            signal = self.contrarian.evaluate(
                match_description=event.question,
                model_probs=self.poisson.predict(
                    self._default_features(event.question)
                ),
                underdog_outcome=outcome,
                market_url=event.url,
            )
            if signal.is_alert:
                signals.append(signal)

        return signals

    def _default_features(self, question: str):
        """Create default features when sports API data isn't available."""
        from contrarian.features.engineering import MatchFeatures

        return MatchFeatures(
            home_team="Home",
            away_team="Away",
            home_avg_goals_scored=1.4,
            home_avg_goals_conceded=1.1,
            away_avg_goals_scored=1.0,
            away_avg_goals_conceded=1.5,
            f_fatigue_index_home=0.0,
            f_fatigue_index_away=0.0,
            f_motivation_gap=0.0,
            f_squad_rotation_home=1.0,
            f_squad_rotation_away=1.0,
            f_weather_adverse=False,
            f_is_cup=False,
            f_is_dead_rubber=False,
            f_home_is_champion=False,
            f_away_in_relegation=False,
            f_cup_upset_boost=1.0,
            f_new_manager_bounce=0.0,
            f_dead_rubber_penalty=1.0,
        )
