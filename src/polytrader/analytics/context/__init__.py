"""
Unified Market Context Service.

Provides a single source of truth for all market context data:
- Factor scores (liquidity, momentum, smart money, etc.)
- Calculated metrics (edge, kelly, value ratio, etc.)
- Exploitability metrics (bias scores, cascade detection, etc.)

Key Features:
- Scheduled calculation with tiered frequency
- Persistent storage for historical analysis
- In-memory caching for low-latency access
- Backtest-compatible point-in-time lookups
- Integration with StrategyContext

Usage:
    from polytrader.analytics.context import MarketContextService, MarketContext

    # Initialize service
    service = MarketContextService(database)
    await service.initialize()

    # Get current context for a market
    context = await service.get_context(market_id, outcome_id)

    # Get historical context (for backtesting)
    context = await service.get_context_as_of(market_id, outcome_id, as_of_time)

    # Batch calculation (scheduled)
    await service.calculate_and_store_batch(markets, tier=1)
"""

from polytrader.analytics.context.models import (
    MarketContext,
    ContextCalculationTier,
    CascadeInfo,
    BiasInfo,
    FactorScores,
    CalculatedMetrics,
    ExploitabilityInfo,
)

from polytrader.analytics.context.market_context_service import (
    MarketContextService,
    create_market_context_service,
)

from polytrader.analytics.context.context_calculator import (
    ContextCalculator,
)

from polytrader.analytics.context.context_storage import (
    ContextStorage,
)

__all__ = [
    # Models
    "MarketContext",
    "ContextCalculationTier",
    "CascadeInfo",
    "BiasInfo",
    "FactorScores",
    "CalculatedMetrics",
    "ExploitabilityInfo",
    # Service
    "MarketContextService",
    "create_market_context_service",
    # Components
    "ContextCalculator",
    "ContextStorage",
]
