"""Telegram bot interface for The Contrarian."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

if TYPE_CHECKING:
    from contrarian.engine import ContrarianEngine

from contrarian.models.contrarian import ContrarianSignal

logger = logging.getLogger(__name__)


def format_alert(signal: ContrarianSignal) -> str:
    """Format a ContrarianSignal into the Telegram alert message."""
    reasons_text = "\n".join(f"  * {r}" for r in signal.reasons)

    return (
        f"🚨 UPSET ALERT 🚨\n"
        f"Match: {signal.match_description}\n"
        f"Bet: {signal.bet_outcome}\n"
        f"💰 Market Price: {signal.market_price * 100:.0f}¢ "
        f"({signal.market_price * 100:.0f}%)\n"
        f"🧠 Model Probability: {signal.model_probability * 100:.0f}%\n"
        f"📈 Expected Value: +{signal.expected_value_pct:.0f}%\n"
        f"Kelly Fraction: {signal.kelly_fraction:.2%} | "
        f"Half-Kelly Bet: ${signal.recommended_bet:.2f}\n"
        f"\nWhy?\n{reasons_text}\n"
        f"\n{signal.market_url}"
    )


def format_value_summary(signals: list[ContrarianSignal]) -> str:
    """Format top value signals into a summary message."""
    if not signals:
        return "No +EV opportunities found at this time."

    lines = ["📊 Top Value Opportunities:\n"]
    for i, s in enumerate(signals[:5], 1):
        lines.append(
            f"{i}. {s.match_description}\n"
            f"   {s.bet_outcome} @ {s.market_price * 100:.0f}¢ → "
            f"Model: {s.model_probability * 100:.0f}% | "
            f"EV: +{s.expected_value_pct:.0f}%"
        )
    return "\n".join(lines)


class ContrarianBot:
    """Async Telegram bot with /scan, /value, and /monitor commands."""

    def __init__(self, token: str, engine: "ContrarianEngine") -> None:
        self.token = token
        self.engine = engine
        self._monitored_urls: dict[int, list[str]] = {}  # chat_id -> urls

    def build_app(self) -> Application:
        """Build and return the telegram Application with handlers."""
        app = Application.builder().token(self.token).build()

        app.add_handler(CommandHandler("start", self._cmd_start))
        app.add_handler(CommandHandler("scan", self._cmd_scan))
        app.add_handler(CommandHandler("value", self._cmd_value))
        app.add_handler(CommandHandler("monitor", self._cmd_monitor))
        app.add_handler(CommandHandler("help", self._cmd_help))

        return app

    # ------------------------------------------------------------------
    # Command handlers
    # ------------------------------------------------------------------

    async def _cmd_start(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        await update.message.reply_text(
            "Welcome to The Contrarian 🎯\n\n"
            "I find +EV underdog opportunities on Polymarket.\n\n"
            "Commands:\n"
            "/scan – Analyze all live markets now\n"
            "/value – Top 3 highest EV trades\n"
            "/monitor <url> – Track a specific market\n"
            "/help – Show this message"
        )

    async def _cmd_scan(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        await update.message.reply_text("Scanning markets... please wait.")
        try:
            signals = await self.engine.run_full_scan()
            alerts = [s for s in signals if s.is_alert]
            if not alerts:
                await update.message.reply_text(
                    "Scan complete. No +EV opportunities found right now."
                )
                return
            for signal in alerts:
                await update.message.reply_text(format_alert(signal))
        except Exception as exc:
            logger.exception("Scan failed")
            await update.message.reply_text(f"Scan error: {exc}")

    async def _cmd_value(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        try:
            signals = await self.engine.run_full_scan()
            # Sort by EV descending, take top 3
            top = sorted(
                [s for s in signals if s.is_alert],
                key=lambda s: s.expected_value_pct,
                reverse=True,
            )[:3]
            await update.message.reply_text(format_value_summary(top))
        except Exception as exc:
            logger.exception("Value command failed")
            await update.message.reply_text(f"Error: {exc}")

    async def _cmd_monitor(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        chat_id = update.effective_chat.id
        args = context.args or []
        if not args:
            await update.message.reply_text(
                "Usage: /monitor <polymarket_url>"
            )
            return

        url = args[0]
        if chat_id not in self._monitored_urls:
            self._monitored_urls[chat_id] = []
        self._monitored_urls[chat_id].append(url)

        await update.message.reply_text(
            f"Now monitoring: {url}\n"
            "You'll receive alerts when the price moves or an edge appears."
        )

    async def _cmd_help(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        await update.message.reply_text(
            "The Contrarian – Polymarket +EV Finder\n\n"
            "/scan – Run analysis on all live sports markets\n"
            "/value – Show top 3 highest expected value trades\n"
            "/monitor <url> – Track a specific Polymarket event\n"
            "/help – Show this message"
        )

    async def send_alert(
        self, chat_id: int, signal: ContrarianSignal
    ) -> None:
        """Send an unsolicited alert to a chat (for scheduled scans)."""
        app = self.build_app()
        async with app:
            await app.bot.send_message(
                chat_id=chat_id, text=format_alert(signal)
            )
