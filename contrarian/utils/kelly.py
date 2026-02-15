"""Kelly Criterion for optimal bet sizing."""


def kelly_criterion(
    true_prob: float, implied_prob: float, bankroll: float = 1.0
) -> dict:
    """Calculate optimal bet size using the Kelly Criterion.

    Args:
        true_prob: Model's estimated true probability (0-1).
        implied_prob: Market-implied probability (0-1).
        bankroll: Total bankroll (default 1.0 for fractional output).

    Returns:
        Dict with kelly_fraction, recommended_bet, expected_value_pct, and edge.
    """
    if implied_prob <= 0 or implied_prob >= 1 or true_prob <= 0:
        return {
            "kelly_fraction": 0.0,
            "recommended_bet": 0.0,
            "expected_value_pct": 0.0,
            "edge": 0.0,
        }

    # Decimal odds from implied probability
    decimal_odds = 1.0 / implied_prob
    b = decimal_odds - 1.0  # net odds (profit per $1 wagered)

    # Kelly formula: f* = (bp - q) / b
    p = true_prob
    q = 1.0 - p
    edge = (b * p) - q

    if edge <= 0:
        return {
            "kelly_fraction": 0.0,
            "recommended_bet": 0.0,
            "expected_value_pct": round(edge / 1 * 100, 2) if b else 0.0,
            "edge": round(edge, 4),
        }

    kelly_f = edge / b
    # Use half-Kelly for safety
    half_kelly = kelly_f / 2.0

    ev_pct = ((true_prob * decimal_odds) - 1.0) * 100.0

    return {
        "kelly_fraction": round(kelly_f, 4),
        "recommended_bet": round(half_kelly * bankroll, 2),
        "expected_value_pct": round(ev_pct, 2),
        "edge": round(edge, 4),
    }
