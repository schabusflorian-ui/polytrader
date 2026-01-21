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
                    except Exception:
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
                    except Exception:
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
            
            _default_registry_instance.register(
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
        except Exception as e:
            logger.warning("agent05_registration_failed", error=str(e))
    
    return _default_registry_instance
