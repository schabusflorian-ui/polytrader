"""
Auto-registration utilities for strategies.

Provides helpers to automatically discover and register strategies
for CLI and batch execution.
"""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path
from typing import Type

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)


def auto_register_strategies(
    registry: StrategyRegistry,
    strategy_module_path: str = "polytrader.signals.polymarket.strategies.examples",
) -> int:
    """Auto-discover and register all strategies from a module.
    
    Scans a module for classes that extend BaseStrategy and registers them
    with the strategy registry. This is useful for CLI and batch execution
    where all strategies should be available.
    
    Args:
        registry: StrategyRegistry to register strategies in.
        strategy_module_path: Python module path to scan (default: examples).
    
    Returns:
        Number of strategies registered.
    
    Example:
        ```python
        registry = StrategyRegistry()
        count = auto_register_strategies(registry)
        print(f"Registered {count} strategies")
        ```
    """
    try:
        module = importlib.import_module(strategy_module_path)
    except ImportError as e:
        logger.warning(
            "strategy_module_not_found",
            module=strategy_module_path,
            error=str(e),
        )
        return 0
    
    registered_count = 0
    
    # Scan module for BaseStrategy subclasses
    for name, obj in inspect.getmembers(module, inspect.isclass):
        # Skip if not a BaseStrategy subclass
        if not issubclass(obj, BaseStrategy) or obj == BaseStrategy:
            continue
        
        # Skip if not defined in this module (imported from elsewhere)
        if obj.__module__ != strategy_module_path:
            continue
        
        try:
            # Create temporary instance to get default config
            temp_instance = obj()
            
            # Extract default config from instance attributes
            default_config = {}
            for attr_name in dir(temp_instance):
                if not attr_name.startswith("_") and attr_name not in ["name", "version", "is_stateful"]:
                    try:
                        attr_value = getattr(temp_instance, attr_name)
                        # Only include simple types (not methods, classes, etc.)
                        if isinstance(attr_value, (int, float, str, bool, type(None))):
                            default_config[attr_name] = attr_value
                    except (AttributeError, TypeError, ValueError):
                        pass
            
            # Register strategy
            registry.register(
                strategy_class=obj,
                default_config=default_config,
                description=f"{obj.__doc__ or ''}".strip().split('\n')[0] if obj.__doc__ else None,
            )
            
            registered_count += 1
            logger.debug(
                "strategy_auto_registered",
                strategy_name=temp_instance.name,
                version=temp_instance.version,
                module=strategy_module_path,
            )
        except Exception as e:
            logger.warning(
                "strategy_auto_registration_failed",
                strategy_class=name,
                error=str(e),
            )
    
    logger.info(
        "strategies_auto_registered",
        count=registered_count,
        module=strategy_module_path,
    )
    
    return registered_count


def register_strategy_from_class(
    registry: StrategyRegistry,
    strategy_class: Type[BaseStrategy],
    default_config: dict | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> bool:
    """Register a single strategy class.
    
    Convenience function to register a strategy with proper metadata extraction.
    
    Args:
        registry: StrategyRegistry to register in.
        strategy_class: Strategy class to register.
        default_config: Optional default configuration.
        description: Optional description.
        tags: Optional tags.
    
    Returns:
        True if registered successfully, False otherwise.
    """
    try:
        # Create instance to extract metadata
        instance = strategy_class()
        
        # Extract config from instance if not provided
        if default_config is None:
            default_config = {}
            for attr_name in dir(instance):
                if not attr_name.startswith("_") and attr_name not in ["name", "version", "is_stateful"]:
                    try:
                        attr_value = getattr(instance, attr_name)
                        if isinstance(attr_value, (int, float, str, bool, type(None))):
                            default_config[attr_name] = attr_value
                    except (AttributeError, TypeError, ValueError):
                        pass
        
        registry.register(
            strategy_class=strategy_class,
            default_config=default_config,
            description=description or (instance.__class__.__doc__ or "").strip().split('\n')[0] if instance.__class__.__doc__ else None,
            tags=tags,
        )
        
        return True
    except Exception as e:
        logger.error(
            "strategy_registration_failed",
            strategy_class=strategy_class.__name__,
            error=str(e),
        )
        return False


_default_registry_instance = None

def get_default_registry() -> StrategyRegistry:
    """Get a StrategyRegistry with all example strategies pre-registered.
    
    This is the recommended way to get a registry for CLI and batch execution.
    Uses a singleton pattern to ensure strategies are registered once.
    
    Returns:
        StrategyRegistry with strategies registered.
    """
    global _default_registry_instance
    
    if _default_registry_instance is None:
        _default_registry_instance = StrategyRegistry()
        
        # Auto-register example strategies
        auto_register_strategies(_default_registry_instance, "polytrader.signals.polymarket.strategies.examples")
        
        # Auto-register Agent 5 strategies
        try:
            from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
            from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import TemporalPatternStrategy
            from polytrader.signals.polymarket.strategies.optimal_timing_strategy import OptimalTimingStrategy
            from polytrader.signals.polymarket.strategies.agent_05_enhanced import Agent05Enhanced

            # Params tuned 2026-03-12: widened entry window (7d->30d was too restrictive,
            # caused 0 trades), lowered signal threshold to let more signals through.
            _default_registry_instance.register(
                TimeDecayStrategy,
                default_config={
                    "min_signal_strength": 0.4,  # Was 0.6 — too strict, filtered all signals
                    "min_time_to_close_hours": 1.0,
                    "early_entry_days": 30.0,  # Was 7.0 — far too narrow for 60d backtests
                    "exit_before_hours": 1.0,
                    "time_decay_threshold": 0.4,  # Was 0.6 — align with signal strength
                },
                description="Event-driven time-decay strategy with resolution proximity trading",
                tags=["timing", "event-driven", "time-decay", "agent05"],
            )
            
            _default_registry_instance.register(
                TemporalPatternStrategy,
                default_config={
                    "min_signal_strength": 0.65,
                    "min_pattern_confidence": 0.60,
                },
                description="Temporal pattern recognition using time-of-day and day-of-week signals",
                tags=["timing", "patterns", "temporal", "agent05"],
            )
            
            _default_registry_instance.register(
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

            _default_registry_instance.register(
                Agent05Enhanced,
                default_config={
                    "enable_smart_money": True,
                    "enable_quality_filter": True,
                    "enable_ensemble": True,
                    "enable_calibration": True,
                    "min_quality_score": 0.4,
                },
                description="Enhanced Agent 5 meta-strategy with smart money, quality filter, ensemble, and calibration",
                tags=["timing", "agent05", "enhanced"],
            )
        except Exception as e:
            logger.warning("agent05_registration_failed", error=str(e))

        # Auto-register Universa Tail Risk strategy (Agent 8)
        try:
            from polytrader.signals.polymarket.strategies.tail_risk_strategy import TailRiskOptionalityStrategy

            # Params tuned 2026-03-12: shorter holds (60d->14d improved Sharpe from -1.62
            # to -0.56), wider probability net, lower multiplier bar.
            # Category filter: sports/entertainment profitable (57%/28% win rate),
            # politics catastrophic (22% win rate on 655 trades).
            _default_registry_instance.register(
                TailRiskOptionalityStrategy,
                default_config={
                    "tail_probability_threshold": 0.15,  # Was 0.10 — wider net catches more opportunities
                    "optionality_multiplier": 6.0,  # Was 10.0 — lower bar, ~7x payoff still attractive
                    "min_time_to_close_hours": 24.0,
                    "max_time_to_close_days": 90.0,
                    "require_high_vol_regime": False,
                    "max_time_exit_days": 14.0,  # Was 60.0 — shorter holds reduce premium decay bleed
                },
                description="Universa-style tail risk optionality: small bets on low-probability outcomes with large payoffs",
                tags=["tail-risk", "optionality", "universa", "agent08"],
                categories_preferred=["sports", "entertainment", "science"],
            )
            # Conservative preset: only signal in high-vol regime (concentrate when optionality more likely mispriced)
            _default_registry_instance.register(
                TailRiskOptionalityStrategy,
                name="tail_risk_optionality_conservative",
                default_config={
                    "name": "tail_risk_optionality_conservative",
                    "tail_probability_threshold": 0.10,
                    "optionality_multiplier": 10.0,
                    "min_time_to_close_hours": 24.0,
                    "max_time_to_close_days": 90.0,
                    "require_high_vol_regime": True,
                    "max_time_exit_days": 60.0,
                },
                description="Universa tail risk optionality (conservative): only in high-vol regime",
                tags=["tail-risk", "optionality", "universa", "agent08", "conservative"],
            )
        except Exception as e:
            logger.warning("tail_risk_registration_failed", error=str(e))

        # Taleb-style tail risk strategies (NO stop-loss, convexity-based)
        try:
            from polytrader.signals.polymarket.strategies.tail_risk_taleb_style import (
                TalebStyleTailRiskStrategy,
                TalebStyleConservativeStrategy,
            )

            # Main Taleb-style strategy (NO stop-loss by default)
            _default_registry_instance.register(
                TalebStyleTailRiskStrategy,
                default_config={
                    "tail_probability_threshold": 0.12,
                    "min_convexity_ratio": 5.0,
                    "min_gamma": 3.0,
                    "enable_stop_loss": False,  # CRITICAL: No stop-loss!
                    "enable_take_profit": False,  # Let winners run
                    "use_trailing_stop_after_profit": True,
                    "trailing_stop_activation_pct": 2.0,
                    "use_mispricing_detection": True,
                },
                description="Taleb-style tail risk: NO stop-loss, convexity-based signals, optionality exits",
                tags=["tail-risk", "taleb", "universa", "agent08", "convexity", "no-stop-loss"],
            )

            # Conservative variant (with minimal safety nets)
            _default_registry_instance.register(
                TalebStyleConservativeStrategy,
                default_config={
                    "enable_stop_loss": True,
                    "stop_loss_pct": -0.70,  # Very wide: 70% loss
                    "enable_take_profit": True,
                    "take_profit_pct": 5.0,  # Very high: 500% profit
                },
                description="Taleb-style conservative: with minimal safety nets (wide stops, high take-profit)",
                tags=["tail-risk", "taleb", "universa", "agent08", "conservative", "safety-nets"],
            )

            logger.info("taleb_style_strategies_registered", count=2)
        except Exception as e:
            logger.warning("taleb_style_registration_failed", error=str(e))

        # Tail risk variants for paper trading comparison (Universa financing approaches)
        try:
            from polytrader.signals.polymarket.strategies.tail_risk_variants import (
                TailRiskVolScaledStrategy,
                FavoriteOverpricingStrategy,
                TailRiskFinancedStrategy,
            )

            # Variant 1: Vol-scaled tail risk (reduce in calm, increase in stress)
            _default_registry_instance.register(
                TailRiskVolScaledStrategy,
                default_config={
                    "tail_probability_threshold": 0.10,
                    "optionality_multiplier": 10.0,
                    "low_vol_scale": 0.5,
                    "high_vol_scale": 1.5,
                    "max_time_exit_days": 60.0,
                },
                description="Tail risk with vol-regime position scaling (reduce bleed in calm, concentrate in stress)",
                tags=["tail-risk", "optionality", "universa", "agent08", "vol-scaled", "paper-trading"],
            )

            # Variant 2: Favorite overpricing (income leg - buy underdog when favorite overpriced)
            # Params tuned 2026-03-12: lower threshold (0.88->0.85, higher was catastrophic
            # per sensitivity), wider underdog range, shorter hold, exclude crypto (15% win rate).
            _default_registry_instance.register(
                FavoriteOverpricingStrategy,
                default_config={
                    "favorite_overpricing_threshold": 0.85,  # Was 0.88 — extreme sensitivity at higher values
                    "min_underdog_price": 0.03,  # Was 0.05 — lower improved performance per sensitivity
                    "max_underdog_price": 0.25,  # Was 0.20 — wider range, less extreme bets
                    "max_time_exit_days": 14.0,  # Was 30.0 — faster exit reduces bleed
                },
                description="Income strategy: buy underdog when favorite is overpriced (financing leg)",
                tags=["income", "financing", "universa", "agent08", "favorite-overpricing", "paper-trading"],
                categories_excluded=["crypto"],
            )

            # Variant 3: Financed tail risk (combined tail + financing)
            _default_registry_instance.register(
                TailRiskFinancedStrategy,
                default_config={
                    "tail_probability_threshold": 0.10,
                    "optionality_multiplier": 10.0,
                    "favorite_overpricing_threshold": 0.88,
                    "min_underdog_price": 0.05,
                    "max_underdog_price": 0.25,
                    "max_time_exit_days_tail": 60.0,
                    "max_time_exit_days_financing": 30.0,
                },
                description="Universa-style financed tail risk: tail bets + income from overpriced favorites",
                tags=["tail-risk", "financing", "universa", "agent08", "self-financing", "paper-trading"],
            )

            logger.info("tail_risk_variants_registered", count=3)
        except Exception as e:
            logger.warning("tail_risk_variants_registration_failed", error=str(e))

        # Technical Execution (Agent 10) - for paper trading and CLI
        try:
            from polytrader.signals.polymarket.strategies.register_technical_execution_strategies import (
                register_technical_execution_strategies,
            )
            register_technical_execution_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("technical_execution_registration_failed", error=str(e))

        # Market Efficiency (Agent 07) - paper trading and deploy_all_agents
        try:
            from polytrader.signals.polymarket.strategies.register_agent07_strategies import (
                register_agent07_strategies,
            )
            register_agent07_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("agent07_registration_failed", error=str(e))

        # Align with TradePlanner: register all agent strategy bundles for paper trading
        try:
            from polytrader.signals.polymarket.strategies.register_orderflow_strategy import (
                register_orderflow_strategy,
            )
            register_orderflow_strategy(_default_registry_instance)
        except Exception as e:
            logger.warning("orderflow_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import (
                register_value_hunter_strategies,
            )
            register_value_hunter_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("value_hunter_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_sentiment_strategies import (
                register_sentiment_strategies,
            )
            register_sentiment_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("sentiment_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import (
                register_arbitrage_strategies,
            )
            register_arbitrage_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("arbitrage_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_agent04_strategies import (
                register_agent04_strategies,
            )
            register_agent04_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("agent04_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_agent06_strategies import (
                register_agent06_strategies,
            )
            register_agent06_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("agent06_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_agent09_strategies import (
                register_agent09_strategies,
            )
            register_agent09_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("agent09_registration_failed", error=str(e))
        try:
            from polytrader.signals.polymarket.strategies.register_microstructure_strategies import (
                register_microstructure_strategies,
            )
            register_microstructure_strategies(_default_registry_instance)
        except Exception as e:
            logger.warning("microstructure_registration_failed", error=str(e))

        # Register strategies that were missing from registry (discovered during research pipeline)
        try:
            from polytrader.signals.polymarket.strategies.sum_of_prob_arbitrage_strategy import SumOfProbArbitrageStrategy
            _default_registry_instance.register(
                SumOfProbArbitrageStrategy,
                description="Sum-of-probabilities arbitrage: exploit mispricing when outcome probabilities don't sum to 1",
                tags=["arbitrage", "agent03"],
            )
        except Exception as e:
            logger.warning("sum_of_prob_arbitrage_registration_failed", error=str(e))

        # BiasExploitationStrategy skipped — uses generate_signal() API,
        # not the analyze() interface required by the backtest engine.

        try:
            from polytrader.signals.polymarket.strategies.technical_pattern_strategy import TechnicalPatternStrategy
            _default_registry_instance.register(
                TechnicalPatternStrategy,
                description="Technical pattern recognition for prediction markets",
                tags=["technical", "patterns", "agent10"],
            )
        except Exception as e:
            logger.warning("technical_pattern_registration_failed", error=str(e))

        # Weather Forecast Strategy (Agent 23) — NWP ensemble vs market prices
        try:
            from polytrader.signals.polymarket.strategies.weather_forecast_strategy import WeatherForecastStrategy
            _default_registry_instance.register(
                WeatherForecastStrategy,
                default_config={},
                description="Weather forecast strategy: NWP ensemble probabilities vs Polymarket prices for daily temperature markets",
                tags=["weather", "value", "ensemble", "agent23"],
            )
        except Exception as e:
            logger.warning("weather_forecast_registration_failed", error=str(e))

        # Counter Strategy (Agent 22) — competitive intelligence, fades crowded archetypes
        try:
            from polytrader.signals.polymarket.strategies.counter_strategy import CounterStrategy
            _default_registry_instance.register(
                CounterStrategy,
                default_config={
                    "min_confidence": 0.55,
                    "regime_confirmation_required": True,
                },
                description=(
                    "Fades predictable participant strategies: momentum bots in mean-reverting "
                    "regimes, overcrowded archetypes with high squeeze risk, and bot-driven "
                    "exhausted cascades. Requires strategy concentration data in market_data."
                ),
                tags=["contrarian", "mean-reversion", "competitive-intelligence", "agent22"],
            )
        except Exception as e:
            logger.warning("counter_strategy_registration_failed", error=str(e))

    return _default_registry_instance
