"""
Polymarket Intelligence Service.

Continuous intelligence gathering, analysis, and insights for all Polymarket markets.
"""

from __future__ import annotations

# Import only models by default to avoid circular dependencies
# Other components can be imported when needed
from polytrader.data.intelligence.models import (
    InsiderRisk,
    MarketIntelligence,
    MarketLifecycleState,
    MarketQualityScore,
    MarketQuery,
    OpportunityType,
    PriceTrend,
    TradingOpportunity,
    WhaleActivity,
)

# Lazy imports for other components to avoid circular dependencies
def get_intelligence_orchestrator():
    """Get IntelligenceOrchestrator (lazy import)."""
    from polytrader.data.intelligence.orchestrator import IntelligenceOrchestrator
    return IntelligenceOrchestrator


def get_intelligence_api():
    """Get IntelligenceAPI (lazy import)."""
    from polytrader.data.intelligence.api import IntelligenceAPI, get_intelligence_api as _get_api
    return _get_api()


def get_intelligence_cache():
    """Get IntelligenceCache (lazy import)."""
    from polytrader.data.intelligence.cache import get_intelligence_cache as _get_cache
    return _get_cache()


__all__ = [
    # Models
    "MarketIntelligence",
    "MarketQualityScore",
    "TradingOpportunity",
    "OpportunityType",
    "PriceTrend",
    "MarketQuery",
    "MarketLifecycleState",
    "WhaleActivity",
    "InsiderRisk",
    # Lazy getters
    "get_intelligence_orchestrator",
    "get_intelligence_api",
    "get_intelligence_cache",
]
