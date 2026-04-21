"""Rule-based sentiment scoring (no ML dependencies)."""

import logging

logger = logging.getLogger(__name__)

# Bullish keywords
BULLISH_KEYWORDS = {
    "beat",
    "surge",
    "rally",
    "jump",
    "soar",
    "break",
    "record",
    "high",
    "gain",
    "profit",
    "growth",
    "strong",
    "bullish",
    "outperform",
    "upgrade",
    "buy",
    "positive",
    "beat",
    "exceeds",
    "rise",
    "upside",
    "momentum",
    "breakthrough",
    "win",
    "success",
}

# Bearish keywords
BEARISH_KEYWORDS = {
    "miss",
    "crash",
    "plunge",
    "drop",
    "fall",
    "loss",
    "warning",
    "weak",
    "bearish",
    "downgrade",
    "sell",
    "negative",
    "decline",
    "risk",
    "concern",
    "downside",
    "struggle",
    "fail",
    "disappointment",
    "cut",
    "reduce",
    "lower",
    "challenge",
}


def compute_sentiment(text: str) -> float:
    """
    Compute sentiment score using rule-based keywords.

    Args:
        text: Text to analyze (title + snippet)

    Returns:
        Sentiment score from -1 (bearish) to +1 (bullish)
    """
    if not text:
        return 0.0

    text_lower = text.lower()
    bullish_count = sum(1 for word in BULLISH_KEYWORDS if word in text_lower)
    bearish_count = sum(1 for word in BEARISH_KEYWORDS if word in text_lower)

    # Normalize to -1 to +1 range
    if bullish_count + bearish_count == 0:
        return 0.0

    net = bullish_count - bearish_count
    max_count = max(bullish_count, bearish_count)
    score = net / max(max_count, 1)
    return max(-1.0, min(1.0, score))
