"""
Kelly bet sizing engine for Polymarket.

Implements Kelly criterion-based position sizing with portfolio optimization,
correlation handling, and adaptive risk management.
"""

from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix

__all__ = [
    "KellyBetSizingEngine",
    "KellyConfig",
    "ActiveBet",
    "CorrelationMatrix",
]
