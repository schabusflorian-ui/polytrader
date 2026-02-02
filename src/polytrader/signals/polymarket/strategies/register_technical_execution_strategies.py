"""
Register Technical Execution Agent strategies.

This module registers all strategies for the Technical Execution Agent
(technical edge and execution optimization).

Production uses the aggressive preset (cost-aware, spread filter, differentiated
params) to maximize returns. Only trade when walk-forward overfitting_score < 1.5
and OOS Sharpe meets your bar (see run_technical_execution_walk_forward.py).
"""

from __future__ import annotations

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.technical_pattern_strategy import (
    TechnicalPatternStrategy,
)

logger = get_logger(__name__)

# Aggressive preset defaults: cost-aware, spread filter, time-to-close 24–168h
# Run walk-forward and only trade when overfitting_score < 1.5.
TECHNICAL_PATTERN_DEFAULT_CONFIG = {
    "technical_signal_threshold": 0.75,
    "macd_fast_period": 10,
    "macd_slow_period": 22,
    "macd_signal_period": 7,
    "adx_period": 14,
    "min_adx_trend": 22.0,
    "adx_max": 42.0,
    "min_histogram_magnitude": None,
    "macd_strength_scale": 0.05,
    "min_ohlcv_bars": 35,
    "use_stochastic_confirmation": True,
    "use_di_alignment": True,
    "min_edge_after_cost_pct": 0.03,
    "assumed_cost_pct": 0.03,
    "max_spread_bps": 150,
    "edge_for_sizing_scale": 0.18,
    "min_hours_to_close": 24.0,
    "max_hours_to_close": 168.0,
    "time_exit_days": 5,
    "trailing_stop_after_pct": 0.12,
    "trailing_distance_pct": 0.04,
}


def register_technical_execution_strategies(registry: StrategyRegistry) -> int:
    """Register all Technical Execution Agent strategies.

    Uses aggressive preset defaults (cost-aware, spread filter, 24–168h time-to-close).
    Calibrate with walk-forward; only trade when overfitting_score < 1.5.

    Args:
        registry: StrategyRegistry to register strategies in.

    Returns:
        Number of strategies registered.
    """
    registered = 0

    try:
        registry.register(
            strategy_class=TechnicalPatternStrategy,
            default_config=TECHNICAL_PATTERN_DEFAULT_CONFIG,
            description="Technical pattern recognition (MACD+Stochastic+DI); cost-aware, spread filter, regime (ADX)",
            tags=["technical", "technical-execution", "pattern-recognition", "macd", "aggressive-preset", "agent10"],
        )
        registered += 1
        logger.info("technical_pattern_recognition_registered", preset="aggressive")
    except Exception as e:
        logger.error(
            "technical_pattern_recognition_registration_failed",
            error=str(e),
        )

    logger.info(
        "technical_execution_strategies_registered",
        count=registered,
    )

    return registered
