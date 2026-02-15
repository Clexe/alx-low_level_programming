"""Centralized configuration loaded from environment variables."""

import os
from dataclasses import dataclass, field


@dataclass
class Config:
    """Application configuration populated from env vars / .env file."""

    # Polymarket
    polymarket_api_url: str = "https://gamma-api.polymarket.com"
    polymarket_clob_url: str = "https://clob.polymarket.com"

    # Sports data
    api_football_key: str = ""
    api_football_url: str = "https://v3.football.api-sports.io"

    # Weather
    openweathermap_key: str = ""

    # Sentiment / LLM
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    newsapi_key: str = ""

    # Telegram
    telegram_bot_token: str = ""
    telegram_allowed_chat_ids: list[int] = field(default_factory=list)

    # Database
    database_url: str = "postgresql://localhost:5432/contrarian"

    # Thresholds
    ev_threshold_pct: float = 5.0  # minimum edge to fire alert
    scan_interval_minutes: int = 30

    @classmethod
    def from_env(cls) -> "Config":
        allowed = os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "")
        chat_ids = [int(x) for x in allowed.split(",") if x.strip()]

        return cls(
            polymarket_api_url=os.getenv(
                "POLYMARKET_API_URL", cls.polymarket_api_url
            ),
            polymarket_clob_url=os.getenv(
                "POLYMARKET_CLOB_URL", cls.polymarket_clob_url
            ),
            api_football_key=os.getenv("API_FOOTBALL_KEY", ""),
            api_football_url=os.getenv(
                "API_FOOTBALL_URL", cls.api_football_url
            ),
            openweathermap_key=os.getenv("OPENWEATHERMAP_KEY", ""),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            newsapi_key=os.getenv("NEWSAPI_KEY", ""),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            telegram_allowed_chat_ids=chat_ids,
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            ev_threshold_pct=float(os.getenv("EV_THRESHOLD_PCT", "5.0")),
            scan_interval_minutes=int(
                os.getenv("SCAN_INTERVAL_MINUTES", "30")
            ),
        )
