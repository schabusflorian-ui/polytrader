"""
Strategy framework for Polymarket trading strategies.

Provides base interfaces and models for implementing pluggable trading strategies.
"""

from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.auto_register import (
    auto_register_strategies,
    register_strategy_from_class,
    get_default_registry,
)
from polytrader.signals.polymarket.strategies.microstructure_strategies import (
    ImbalanceReversionStrategy,
    InformedFlowFollowingStrategy,
)
from polytrader.signals.polymarket.strategies.information_asymmetry_strategy import (
    InformationAsymmetryStrategy,
)
from polytrader.signals.polymarket.strategies.whale_following_strategy import (
    WhaleFollowingStrategy,
)
from polytrader.signals.polymarket.strategies.information_flow_strategy import (
    InformationFlowStrategy,
)
from polytrader.signals.polymarket.strategies.predictive_orderflow_strategy import (
    PredictiveOrderFlowStrategy,
)
from polytrader.signals.polymarket.strategies.register_agent04_strategies import (
    register_agent04_strategies,
)
from polytrader.signals.polymarket.strategies.time_decay_strategy import (
    TimeDecayStrategy,
)
from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import (
    TemporalPatternStrategy,
)
from polytrader.signals.polymarket.strategies.optimal_timing_strategy import (
    OptimalTimingStrategy,
)
from polytrader.signals.polymarket.strategies.tail_risk_strategy import (
    TailRiskOptionalityStrategy,
)
from polytrader.signals.polymarket.strategies.tail_risk_taleb_style import (
    TalebStyleTailRiskStrategy,
    TalebStyleConservativeStrategy,
    TailAnalysis,
)
from polytrader.signals.polymarket.strategies.tail_risk_position_manager import (
    TailRiskPositionManager,
    TailExitRecommendation,
    PortfolioBleedStatus,
)
from polytrader.signals.polymarket.strategies.technical_pattern_strategy import (
    TechnicalPatternStrategy,
)
from polytrader.signals.polymarket.strategies.register_technical_execution_strategies import (
    register_technical_execution_strategies,
)
from polytrader.signals.polymarket.strategies.sum_of_prob_arbitrage_strategy import (
    SumOfProbArbitrageStrategy,
    SumOfProbArbitrageScanner,
)
from polytrader.signals.polymarket.strategies.convergence_calibration import (
    ConvergenceCalibrator,
    ConvergenceProfile,
    MarketCategory,
    get_calibrator,
)

__all__ = [
    "BaseStrategy",
    "MarketData",
    "StrategyContext",
    "StrategyResult",
    "StrategyRegistry",
    "ImbalanceReversionStrategy",
    "InformedFlowFollowingStrategy",
    "InformationAsymmetryStrategy",
    "WhaleFollowingStrategy",
    "InformationFlowStrategy",
    "PredictiveOrderFlowStrategy",
    "TimeDecayStrategy",
    "TemporalPatternStrategy",
    "OptimalTimingStrategy",
    "TailRiskOptionalityStrategy",
    "TechnicalPatternStrategy",
    "register_agent04_strategies",
    "register_technical_execution_strategies",
    "auto_register_strategies",
    "register_strategy_from_class",
    "get_default_registry",
    # New strategy enhancements
    "SumOfProbArbitrageStrategy",
    "SumOfProbArbitrageScanner",
    "ConvergenceCalibrator",
    "ConvergenceProfile",
    "MarketCategory",
    "get_calibrator",
    # Taleb-style tail risk (Cross-Domain Alpha)
    "TalebStyleTailRiskStrategy",
    "TalebStyleConservativeStrategy",
    "TailAnalysis",
    "TailRiskPositionManager",
    "TailExitRecommendation",
    "PortfolioBleedStatus",
]

# Auto-register Agent 5 strategies on module import
def _register_agent05_strategies():
    """Auto-register Agent 5 strategies when module is imported."""
    try:
        registry = get_default_registry()
        
        # Register TimeDecayStrategy
        registry.register(
            TimeDecayStrategy,
            default_config={
                "min_signal_strength": 0.6,
                "min_time_to_close_hours": 1.0,
                "early_entry_days": 7.0,
                "exit_before_hours": 1.0,
                "time_decay_threshold": 0.6,
            },
            description="Event-driven time-decay strategy with resolution proximity trading",
            tags=["timing", "event-driven", "time-decay", "agent05"],
        )
        
        # Register TemporalPatternStrategy
        registry.register(
            TemporalPatternStrategy,
            default_config={
                "min_signal_strength": 0.65,
                "min_pattern_confidence": 0.60,
            },
            description="Temporal pattern recognition using time-of-day and day-of-week signals",
            tags=["timing", "patterns", "temporal", "agent05"],
        )
        
        # Register OptimalTimingStrategy
        registry.register(
            OptimalTimingStrategy,
            default_config={
                "min_signal_strength": 0.65,
                "min_timing_quality": 0.60,
                "min_expected_return": 0.05,
                "max_hold_days": 5.0,
            },
            description="Optimal timing strategy using convergence models for entry/exit optimization",
            tags=["timing", "optimization", "convergence", "agent05"],
        )
    except Exception:
        # Silently fail if registration fails (e.g., during imports before registry is ready)
        pass

_register_agent05_strategies()
