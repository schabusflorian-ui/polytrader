"""
Alternative data sources for Polymarket.

Includes:
- News sentiment analysis
- Social media sentiment (Reddit, Twitter)
- Cross-platform market data (Kalshi, Manifold)
"""

from polytrader.data.alternative.sentiment_engine import (
    SentimentEngine,
    SentimentResult,
    PolymarketFinancialLexicon,
)

__all__ = [
    "SentimentEngine",
    "SentimentResult",
    "PolymarketFinancialLexicon",
]
