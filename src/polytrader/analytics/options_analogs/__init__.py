"""
Options Analogs - Options Trading Concepts Applied to Prediction Markets.

This module adapts options trading concepts to prediction markets:
- Greeks: Delta, Gamma, Theta, Vega for binary markets
- Volatility Smile: Implied volatility analysis across probability levels
- Convexity Analysis: Payoff curvature measurement

Inspired by practitioners like:
- Mark Spitznagel (Universa) - Tail risk and convexity
- Nassim Taleb - Black swan investing
- Ed Thorp - Options pricing and Kelly criterion
"""

from polytrader.analytics.options_analogs.greeks_calculator import (
    GreeksCalculator,
    PredictionMarketGreeks,
    ConvexityMetrics,
)
from polytrader.analytics.options_analogs.volatility_smile import (
    VolatilitySmileAnalyzer,
    VolatilitySmile,
    ImpliedVolatility,
)

__all__ = [
    "GreeksCalculator",
    "PredictionMarketGreeks",
    "ConvexityMetrics",
    "VolatilitySmileAnalyzer",
    "VolatilitySmile",
    "ImpliedVolatility",
]
