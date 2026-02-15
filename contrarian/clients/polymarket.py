"""Polymarket Gamma API and CLOB API client."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class MarketOutcome:
    """A single outcome token within a market."""

    token_id: str
    outcome: str
    price: float  # 0.0 – 1.0
    implied_prob: float  # same as price, made explicit

    @property
    def implied_prob_pct(self) -> float:
        return round(self.implied_prob * 100, 2)


@dataclass
class PolymarketEvent:
    """Represents a Polymarket event with its outcomes."""

    condition_id: str
    question: str
    slug: str
    category: str
    end_date: str
    outcomes: list[MarketOutcome]
    volume: float
    liquidity: float
    spread: float
    url: str

    @property
    def is_sports_football(self) -> bool:
        cat = self.category.lower()
        return "sport" in cat or "football" in cat or "soccer" in cat


class PolymarketClient:
    """Fetch and parse active markets from the Polymarket Gamma API."""

    def __init__(self, api_url: str, clob_url: str) -> None:
        self.api_url = api_url.rstrip("/")
        self.clob_url = clob_url.rstrip("/")
        self._http = httpx.AsyncClient(timeout=30)

    async def close(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------
    # Gamma API helpers
    # ------------------------------------------------------------------

    async def _get(self, path: str, params: dict | None = None) -> Any:
        url = f"{self.api_url}{path}"
        resp = await self._http.get(url, params=params or {})
        resp.raise_for_status()
        return resp.json()

    async def fetch_active_markets(
        self,
        category: str = "sports",
        limit: int = 50,
        active: bool = True,
        closed: bool = False,
    ) -> list[dict]:
        """Return raw market dicts from the Gamma API."""
        params: dict[str, Any] = {
            "limit": limit,
            "active": str(active).lower(),
            "closed": str(closed).lower(),
        }
        if category:
            params["tag"] = category
        data = await self._get("/markets", params=params)
        if isinstance(data, list):
            return data
        return data.get("data", data.get("markets", []))

    async def fetch_market_by_id(self, condition_id: str) -> dict | None:
        try:
            return await self._get(f"/markets/{condition_id}")
        except httpx.HTTPStatusError:
            return None

    # ------------------------------------------------------------------
    # CLOB (order-book) helpers
    # ------------------------------------------------------------------

    async def fetch_orderbook(self, token_id: str) -> dict:
        url = f"{self.clob_url}/book"
        resp = await self._http.get(url, params={"token_id": token_id})
        resp.raise_for_status()
        return resp.json()

    async def compute_spread(self, token_id: str) -> float:
        """Best ask – best bid. Returns 0 if book is empty."""
        book = await self.fetch_orderbook(token_id)
        bids = book.get("bids", [])
        asks = book.get("asks", [])
        if not bids or not asks:
            return 0.0
        best_bid = max(float(b["price"]) for b in bids)
        best_ask = min(float(a["price"]) for a in asks)
        return round(best_ask - best_bid, 4)

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------

    def parse_event(self, raw: dict) -> PolymarketEvent:
        """Convert a raw Gamma API market dict into a PolymarketEvent."""
        outcomes: list[MarketOutcome] = []
        tokens = raw.get("tokens", raw.get("clobTokenIds", []))
        outcome_labels = raw.get("outcomes", [])
        outcome_prices = raw.get("outcomePrices", [])

        if isinstance(outcome_prices, str):
            import json

            outcome_prices = json.loads(outcome_prices)

        for idx, label in enumerate(outcome_labels):
            price = float(outcome_prices[idx]) if idx < len(outcome_prices) else 0.0
            token_id = ""
            if isinstance(tokens, list) and idx < len(tokens):
                tok = tokens[idx]
                token_id = tok if isinstance(tok, str) else tok.get("token_id", "")
            outcomes.append(
                MarketOutcome(
                    token_id=token_id,
                    outcome=label,
                    price=price,
                    implied_prob=price,
                )
            )

        slug = raw.get("slug", raw.get("market_slug", ""))
        url = f"https://polymarket.com/event/{slug}" if slug else ""

        return PolymarketEvent(
            condition_id=raw.get("conditionId", raw.get("condition_id", "")),
            question=raw.get("question", ""),
            slug=slug,
            category=raw.get("groupItemTitle", raw.get("category", "")),
            end_date=raw.get("endDate", raw.get("end_date_iso", "")),
            outcomes=outcomes,
            volume=float(raw.get("volume", 0)),
            liquidity=float(raw.get("liquidity", 0)),
            spread=0.0,
            url=url,
        )

    async def get_sports_events(self, limit: int = 50) -> list[PolymarketEvent]:
        """Fetch active sports markets and return parsed events."""
        raw_markets = await self.fetch_active_markets(
            category="sports", limit=limit
        )
        events = [self.parse_event(m) for m in raw_markets]
        return events
