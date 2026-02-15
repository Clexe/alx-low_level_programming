"""Main entry point – runs the Telegram bot with periodic scanning."""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from dotenv import load_dotenv

from contrarian.bot.telegram_bot import ContrarianBot, format_alert
from contrarian.engine import ContrarianEngine
from contrarian.utils.config import Config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def scheduled_scan(
    engine: ContrarianEngine, config: Config, bot: ContrarianBot
) -> None:
    """Run periodic scans and push alerts to configured chats."""
    while True:
        logger.info("Running scheduled scan...")
        try:
            signals = await engine.run_full_scan()
            alerts = [s for s in signals if s.is_alert]
            logger.info("Scan found %d alerts out of %d signals", len(alerts), len(signals))

            for chat_id in config.telegram_allowed_chat_ids:
                for signal in alerts:
                    try:
                        await bot.send_alert(chat_id, signal)
                    except Exception:
                        logger.exception(
                            "Failed to send alert to chat %d", chat_id
                        )
        except Exception:
            logger.exception("Scheduled scan failed")

        await asyncio.sleep(config.scan_interval_minutes * 60)


def main() -> None:
    """Start the bot and the background scanner."""
    load_dotenv()
    config = Config.from_env()

    if not config.telegram_bot_token:
        logger.error("TELEGRAM_BOT_TOKEN not set. Exiting.")
        sys.exit(1)

    engine = ContrarianEngine(config)
    bot = ContrarianBot(token=config.telegram_bot_token, engine=engine)
    app = bot.build_app()

    # Schedule background scanning
    loop = asyncio.new_event_loop()

    async def post_init(_app) -> None:
        loop.create_task(scheduled_scan(engine, config, bot))

    app.post_init = post_init

    logger.info(
        "Starting The Contrarian bot (scan interval: %d min)",
        config.scan_interval_minutes,
    )
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
