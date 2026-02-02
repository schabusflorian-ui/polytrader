"""
Register all Agent 09 (Systematic Portfolio) strategies.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import MarketType
from polytrader.signals.polymarket.strategies.regime_adaptive_systematic_strategy import (
    RegimeAdaptiveSystematicStrategy,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.systematic_risk_parity_strategy import (
    SystematicRiskParityStrategy,
)
from polytrader.signals.polymarket.strategies.thorp_quantitative_strategy import (
    ThorpQuantitativeStrategy,
)

logger = get_logger(__name__)


def register_agent09_strategies(registry: StrategyRegistry) -> int:
    """Register all Agent 09 (Systematic Portfolio) strategies.

    Agent 09 specializes in portfolio-level systematic strategies:
    1. Systematic Risk Parity - risk-adjusted signal strength (inverse vol), momentum direction
    2. Regime-Adaptive Systematic - same logic with regime-based confidence scaling

    Args:
        registry: Strategy registry.

    Returns:
        Number of strategies registered.
    """
    registered = 0

    try:
        registry.register(
            strategy_class=SystematicRiskParityStrategy,
            default_config={
                "lookback_bars": 20,
                "min_bars": 10,
                "min_abs_return_for_signal": 0.015,
                "min_sharpe_for_signal": 0.0,
                "require_medium_alignment": True,
                "max_sharpe_for_strength": 2.0,
                "stop_loss_pct": -0.10,
                "take_profit_pct": 0.40,
                "time_exit_hours": 24.0,
                "use_trailing_stop": True,
                "trailing_distance_pct": 0.08,
            },
            description="Systematic risk parity - asymmetric bands, high-edge uncap, context-aware (Agent 09)",
            tags=["systematic", "risk-parity", "portfolio", "agent09"],
            min_liquidity=Decimal("1"),
        )
        logger.info("systematic_risk_parity_registered")
        registered += 1
    except Exception as e:
        logger.error("systematic_risk_parity_registration_failed", error=str(e))

    try:
        registry.register(
            strategy_class=RegimeAdaptiveSystematicStrategy,
            default_config={
                "lookback_bars": 20,
                "min_bars": 10,
                "min_abs_return_for_signal": 0.015,
                "min_sharpe_for_signal": 0.0,
                "high_vol_threshold": 0.05,
                "high_vol_confidence_scale": 0.6,
                "trend_strength_threshold": 0.5,
                "range_regime_scale": 0.75,
                "skip_range_regime": True,
                "stop_loss_pct": -0.10,
                "take_profit_pct": 0.40,
                "time_exit_hours": 24.0,
                "use_trailing_stop": True,
                "trailing_distance_pct": 0.08,
            },
            description="Regime-adaptive systematic - no signal in range, asymmetric bands (Agent 09)",
            tags=["systematic", "regime-adaptive", "portfolio", "agent09"],
            min_liquidity=Decimal("1"),
        )
        logger.info("regime_adaptive_systematic_registered")
        registered += 1
    except Exception as e:
        logger.error("regime_adaptive_systematic_registration_failed", error=str(e))

    try:
        registry.register(
            strategy_class=ThorpQuantitativeStrategy,
            default_config={
                "lookback_bars": 20,
                "min_bars": 10,
                "kelly_fraction": 0.25,
                "max_strength": 0.5,
                "max_edge_for_cap": 0.15,
                "min_abs_return_for_signal": 0.015,
                "require_medium_alignment": True,
                "stop_loss_pct": -0.10,
                "take_profit_pct": 0.40,
                "time_exit_hours": 24.0,
                "use_trailing_stop": True,
                "trailing_distance_pct": 0.08,
            },
            description="Thorp/Kelly-style - multi-horizon, medium alignment, asymmetric bands (Agent 09)",
            tags=["systematic", "thorp", "kelly", "portfolio", "agent09"],
            min_liquidity=Decimal("1"),
        )
        logger.info("thorp_quantitative_registered")
        registered += 1
    except Exception as e:
        logger.error("thorp_quantitative_registration_failed", error=str(e))

    logger.info("agent09_strategies_registered", count=registered)
    return registered
