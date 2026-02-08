"""
Strategy type mappings for risk profile assignment.

Maps each strategy name to its StrategyType for optimal risk controls.
"""

from polytrader.risk.polymarket.strategy_risk_profiles import StrategyType

# Strategy name → StrategyType mapping
STRATEGY_TYPE_MAP = {
    # === ARBITRAGE - Microstructure ===
    "orderflow_strategy": StrategyType.ARBITRAGE_MICROSTRUCTURE,
    "spread_capture_strategy": StrategyType.ARBITRAGE_MICROSTRUCTURE,
    "register_orderflow_strategy": StrategyType.ARBITRAGE_MICROSTRUCTURE,
    "predictive_orderflow_strategy": StrategyType.ARBITRAGE_MICROSTRUCTURE,
    "liquidity_farming_strategy": StrategyType.ARBITRAGE_MICROSTRUCTURE,

    # === ARBITRAGE - Statistical ===
    "statistical_arbitrage_strategy": StrategyType.ARBITRAGE_STATISTICAL,
    "sum_of_prob_arbitrage_strategy": StrategyType.ARBITRAGE_STATISTICAL,
    "market_efficiency_strategy": StrategyType.ARBITRAGE_STATISTICAL,

    # === ARBITRAGE - Correlation ===
    "correlation_arbitrage_strategy": StrategyType.ARBITRAGE_CORRELATION,
    "cross_platform_arbitrage_strategy": StrategyType.ARBITRAGE_CORRELATION,
    "triangular_arbitrage_strategy": StrategyType.ARBITRAGE_CORRELATION,

    # === MOMENTUM ===
    "momentum_value_strategy": StrategyType.MOMENTUM,
    "trend_strategy": StrategyType.MOMENTUM,
    "technical_pattern_strategy": StrategyType.MOMENTUM,
    "regime_adaptive_systematic_strategy": StrategyType.MOMENTUM,
    "systematic_risk_parity_strategy": StrategyType.MOMENTUM,

    # === MEAN REVERSION ===
    "mean_reversion_value_strategy": StrategyType.MEAN_REVERSION,
    "mean_reversion_strategy": StrategyType.MEAN_REVERSION,
    "sentiment_mean_reversion_strategy": StrategyType.MEAN_REVERSION,
    "contrarian_strategy": StrategyType.MEAN_REVERSION,
    "volatility_sentiment_strategy": StrategyType.MEAN_REVERSION,

    # === VALUE ===
    "time_decay_strategy": StrategyType.VALUE,
    "time_decay_value_strategy": StrategyType.VALUE,
    "bonding_strategy": StrategyType.VALUE,
    "optimal_timing_strategy": StrategyType.VALUE,
    "thorp_quantitative_strategy": StrategyType.VALUE,

    # === WHALE FOLLOWING ===
    "whale_following_strategy": StrategyType.WHALE_FOLLOWING,
    "smart_money_strategy": StrategyType.WHALE_FOLLOWING,
    "information_asymmetry_strategy": StrategyType.WHALE_FOLLOWING,
    "insider_signal_strategy": StrategyType.WHALE_FOLLOWING,
    "information_flow_strategy": StrategyType.WHALE_FOLLOWING,

    # === SENTIMENT FOLLOWING ===
    "sentiment_divergence_strategy": StrategyType.SENTIMENT_FOLLOWING,
    "learning_strategy": StrategyType.SENTIMENT_FOLLOWING,

    # === TAIL RISK ===
    "tail_risk_strategy": StrategyType.TAIL_RISK,
    "bias_exploitation_strategy": StrategyType.TAIL_RISK,

    # === NEWS EVENT ===
    "temporal_pattern_strategy": StrategyType.NEWS_EVENT,
    "open_interest_strategy": StrategyType.NEWS_EVENT,

    # === CUSTOM (using EdgeDecayModel or custom logic) ===
    "quality_selector_strategy": StrategyType.DEFAULT,
}


def get_strategy_type(strategy_name: str) -> StrategyType:
    """
    Get the strategy type for a given strategy name.

    Args:
        strategy_name: Name of the strategy.

    Returns:
        StrategyType enum value.
    """
    return STRATEGY_TYPE_MAP.get(strategy_name, StrategyType.DEFAULT)


def get_strategy_type_str(strategy_name: str) -> str:
    """
    Get the strategy type string for a given strategy name.

    Args:
        strategy_name: Name of the strategy.

    Returns:
        StrategyType value as string.
    """
    return get_strategy_type(strategy_name).value
