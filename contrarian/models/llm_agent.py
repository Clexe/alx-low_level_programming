"""LLM-based qualitative sentiment and news analysis agent."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)

CHAOS_SCORE_PROMPT = """\
You are a sports betting analyst. Analyze the following news snippets about \
a football team and output a JSON object with exactly two keys:

1. "chaos_score": a float from 0.0 to 1.0, where:
   - 0.0 = completely stable, no disruption
   - 0.5 = moderate uncertainty
   - 1.0 = extreme internal chaos (manager fired, player revolt, etc.)

2. "reasoning": a single sentence explaining the score.

Focus on these chaos indicators:
- Manager sacked or rumored to be sacked
- Key player injuries revealed last-minute
- Fan protests or board instability
- Internal conflicts, player transfer drama
- Star player illness / personal issues

News snippets:
{news_text}

Respond with ONLY valid JSON, no markdown.
"""

SENTIMENT_PROMPT = """\
Analyze the overall public sentiment towards this football team based on \
recent social media and news. Output a JSON object with:

1. "sentiment_score": float 0.0 (very negative) to 1.0 (euphoric/overhyped)
2. "is_overbought": boolean - true if public opinion is unrealistically positive
3. "reasoning": one sentence explanation

Team: {team_name}
Recent text: {text}

Respond with ONLY valid JSON, no markdown.
"""


@dataclass
class ChaosAnalysis:
    chaos_score: float  # 0-1
    reasoning: str


@dataclass
class SentimentAnalysis:
    sentiment_score: float  # 0-1
    is_overbought: bool
    reasoning: str


class LLMSentimentAgent:
    """Uses OpenAI or Anthropic APIs to analyze qualitative factors."""

    def __init__(
        self,
        openai_api_key: str = "",
        anthropic_api_key: str = "",
    ) -> None:
        self.openai_key = openai_api_key
        self.anthropic_key = anthropic_api_key
        self._http = httpx.AsyncClient(timeout=60)

    async def close(self) -> None:
        await self._http.aclose()

    async def _call_openai(self, prompt: str) -> str:
        resp = await self._http.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.openai_key}"},
            json={
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 300,
            },
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    async def _call_anthropic(self, prompt: str) -> str:
        resp = await self._http.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.anthropic_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-sonnet-4-20250514",
                "max_tokens": 300,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        resp.raise_for_status()
        content = resp.json()["content"]
        return content[0]["text"] if content else ""

    async def _call_llm(self, prompt: str) -> str:
        """Call whichever LLM API is configured."""
        if self.anthropic_key:
            return await self._call_anthropic(prompt)
        if self.openai_key:
            return await self._call_openai(prompt)
        logger.warning("No LLM API key configured, returning default")
        return '{"chaos_score": 0.0, "reasoning": "No LLM configured"}'

    def _parse_json(self, text: str) -> dict:
        """Robustly parse JSON from LLM output."""
        text = text.strip()
        # Strip markdown code fences if present
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(
                l for l in lines if not l.strip().startswith("```")
            )
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            logger.error("Failed to parse LLM JSON: %s", text[:200])
            return {}

    async def analyze_chaos(self, news_text: str) -> ChaosAnalysis:
        """Analyze news for internal team chaos indicators."""
        prompt = CHAOS_SCORE_PROMPT.format(news_text=news_text)
        raw = await self._call_llm(prompt)
        data = self._parse_json(raw)
        return ChaosAnalysis(
            chaos_score=float(data.get("chaos_score", 0.0)),
            reasoning=data.get("reasoning", "Unable to analyze"),
        )

    async def analyze_sentiment(
        self, team_name: str, text: str
    ) -> SentimentAnalysis:
        """Analyze public sentiment for a team."""
        prompt = SENTIMENT_PROMPT.format(team_name=team_name, text=text)
        raw = await self._call_llm(prompt)
        data = self._parse_json(raw)
        return SentimentAnalysis(
            sentiment_score=float(data.get("sentiment_score", 0.5)),
            is_overbought=bool(data.get("is_overbought", False)),
            reasoning=data.get("reasoning", "Unable to analyze"),
        )
