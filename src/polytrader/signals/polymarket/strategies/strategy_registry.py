"""
Strategy registry for plugin-style strategy discovery and management.

Allows dynamic registration, discovery, and instantiation of strategies.
Integrates with StrategyLifecycleTracker for survivorship bias prevention.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional, Type

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models_polymarket import MarketType
from polytrader.signals.polymarket.market_conditions import MarketConditions
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


def _get_lifecycle_tracker():
    """Lazy import to avoid circular dependency."""
    try:
        from polytrader.signals.polymarket.strategy_lifecycle import get_lifecycle_tracker
        return get_lifecycle_tracker()
    except (ImportError, RuntimeError, AttributeError):
        return None


class StrategyMetadata:
    """Metadata about a registered strategy.
    
    Includes market preferences for filtering markets before analysis.
    This reduces computational waste by only analyzing relevant markets.
    """

    def __init__(
        self,
        strategy_class: Type[BaseStrategy],
        default_config: dict[str, Any],
        description: Optional[str] = None,
        tags: Optional[list[str]] = None,
        name: Optional[str] = None,
        version: Optional[str] = None,
        # Market preferences (Phase 1 enhancement)
        categories_preferred: Optional[list[str]] = None,
        categories_excluded: Optional[list[str]] = None,
        market_types_preferred: Optional[list[MarketType]] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_liquidity: Optional[Decimal] = None,
        max_time_to_close_hours: Optional[float] = None,
        min_time_to_close_hours: Optional[float] = None,
    ):
        """Initialize strategy metadata.
        
        Args:
            strategy_class: The strategy class.
            default_config: Default configuration for the strategy.
            description: Human-readable description.
            tags: Tags for categorization (e.g., ["trend", "momentum"]).
            name: Strategy name (extracted from instance if None).
            version: Strategy version (extracted from instance if None).
            
            Market preferences (optional):
            categories_preferred: List of preferred categories (e.g., ["politics", "crypto"]).
            categories_excluded: List of categories to exclude.
            market_types_preferred: List of preferred market types (e.g., [MarketType.BINARY]).
            min_volume_24h: Minimum 24h volume requirement.
            min_liquidity: Minimum liquidity requirement.
            max_time_to_close_hours: Maximum hours until market closes.
            min_time_to_close_hours: Minimum hours until market closes.
        """
        self.strategy_class = strategy_class
        self.default_config = default_config
        self.description = description or ""
        self.tags = tags or []
        
        # Market preferences
        self.categories_preferred = categories_preferred
        self.categories_excluded = categories_excluded
        self.market_types_preferred = market_types_preferred
        self.min_volume_24h = min_volume_24h
        self.min_liquidity = min_liquidity
        self.max_time_to_close_hours = max_time_to_close_hours
        self.min_time_to_close_hours = min_time_to_close_hours
        
        # Extract name and version from strategy instance if not provided
        if name is None or version is None:
            try:
                temp_instance = strategy_class()
                self.name = name or temp_instance.name
                self.version = version or temp_instance.version
            except (TypeError, ValueError, AttributeError, RuntimeError):
                # Fallback if instantiation fails
                self.name = name or strategy_class.__name__
                self.version = version or "1.0.0"
        else:
            self.name = name
            self.version = version
    
    def get_parameters(self) -> dict[str, Any]:
        """Get strategy parameters from default config.
        
        Returns:
            Dictionary of parameter names to default values.
        """
        return self.default_config.copy()


class StrategyRegistry:
    """Registry for strategy discovery and management.
    
    This registry allows strategies to be:
    - Registered dynamically
    - Discovered by name
    - Instantiated with custom configuration
    - Filtered by market conditions
    
    Example:
        ```python
        registry = StrategyRegistry()
        
        # Register a strategy
        registry.register(MyStrategy, {"param1": 10}, description="My custom strategy")
        
        # Create an instance
        strategy = registry.create_instance("my_strategy", {"param1": 20})
        
        # List available strategies
        strategies = registry.list_available(market_conditions)
        ```
    """

    def __init__(self):
        """Initialize empty registry."""
        self._strategies: dict[str, StrategyMetadata] = {}

    def register(
        self,
        strategy_class: Type[BaseStrategy],
        default_config: Optional[dict[str, Any]] = None,
        description: Optional[str] = None,
        tags: Optional[list[str]] = None,
        name: Optional[str] = None,
        # Market preferences
        categories_preferred: Optional[list[str]] = None,
        categories_excluded: Optional[list[str]] = None,
        market_types_preferred: Optional[list[MarketType]] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_liquidity: Optional[Decimal] = None,
        max_time_to_close_hours: Optional[float] = None,
        min_time_to_close_hours: Optional[float] = None,
    ) -> None:
        """Register a strategy class.
        
        Args:
            strategy_class: Strategy class to register (must extend BaseStrategy).
            default_config: Default configuration for the strategy.
            description: Human-readable description.
            tags: Tags for categorization.
            name: Override strategy name (uses strategy.name() if not provided).
            
            Market preferences (optional):
            categories_preferred: List of preferred categories.
            categories_excluded: List of categories to exclude.
            market_types_preferred: List of preferred market types.
            min_volume_24h: Minimum 24h volume requirement.
            min_liquidity: Minimum liquidity requirement.
            max_time_to_close_hours: Maximum hours until market closes.
            min_time_to_close_hours: Minimum hours until market closes.
            
        Raises:
            ValueError: If strategy is already registered or invalid.
        """
        # Create a temporary instance to get the name
        try:
            temp_instance = strategy_class()
            strategy_name = name or temp_instance.name
        except Exception as e:
            # Track registration failure
            lifecycle_tracker = _get_lifecycle_tracker()
            if lifecycle_tracker:
                lifecycle_tracker.record_registration(
                    strategy_name=name or strategy_class.__name__,
                    success=False,
                    error_message=str(e),
                    error_type=type(e).__name__,
                    triggered_by="strategy_registry",
                )
            raise ValueError(f"Cannot instantiate strategy to get name: {e}")

        if strategy_name in self._strategies:
            logger.warning(
                "strategy_already_registered",
                strategy_name=strategy_name,
                action="overwriting",
            )

        # Extract name and version from strategy instance
        try:
            temp_instance = strategy_class()
            extracted_name = name or temp_instance.name
            extracted_version = temp_instance.version
        except (TypeError, ValueError, AttributeError, RuntimeError):
            extracted_name = name or strategy_class.__name__
            extracted_version = "1.0.0"
        
        self._strategies[strategy_name] = StrategyMetadata(
            strategy_class=strategy_class,
            default_config=default_config or {},
            description=description,
            tags=tags or [],
            name=extracted_name,
            version=extracted_version,
            # Market preferences
            categories_preferred=categories_preferred,
            categories_excluded=categories_excluded,
            market_types_preferred=market_types_preferred,
            min_volume_24h=min_volume_24h,
            min_liquidity=min_liquidity,
            max_time_to_close_hours=max_time_to_close_hours,
            min_time_to_close_hours=min_time_to_close_hours,
        )

        # Track successful registration
        lifecycle_tracker = _get_lifecycle_tracker()
        if lifecycle_tracker:
            lifecycle_tracker.record_registration(
                strategy_name=strategy_name,
                version=extracted_version,
                success=True,
                triggered_by="strategy_registry",
                metadata={
                    "description": description,
                    "tags": tags or [],
                    "categories_preferred": categories_preferred,
                },
            )

        logger.info(
            "strategy_registered",
            strategy_name=strategy_name,
            description=description,
            tags=tags,
        )

    def get(self, name: str) -> Optional[StrategyMetadata]:
        """Get strategy metadata by name.
        
        Args:
            name: Strategy name.
            
        Returns:
            Strategy metadata or None if not found.
        """
        return self._strategies.get(name)

    def list_available(
        self, market_conditions: Optional[MarketConditions] = None
    ) -> list[str]:
        """List available strategy names.
        
        Args:
            market_conditions: Optional market conditions to filter strategies.
            
        Returns:
            List of strategy names.
        """
        if market_conditions is None:
            return list(self._strategies.keys())

        # For now, return all strategies
        # In the future, can filter based on market conditions and tags
        return list(self._strategies.keys())

    def create_instance(
        self, name: str, config: Optional[dict[str, Any]] = None
    ) -> BaseStrategy:
        """Create a strategy instance.
        
        Args:
            name: Strategy name.
            config: Configuration to override defaults.
            
        Returns:
            Strategy instance.
            
        Raises:
            ValueError: If strategy not found or cannot be instantiated.
        """
        metadata = self.get(name)
        if metadata is None:
            raise ValueError(f"Strategy '{name}' not found in registry")

        # Merge config with defaults
        merged_config = {**metadata.default_config, **(config or {})}

        try:
            # Try to instantiate with config
            if merged_config:
                instance = metadata.strategy_class(**merged_config)
            else:
                instance = metadata.strategy_class()

            sampled_debug(
                logger,
                "strategy_instance_created",
                strategy_name=name,
                config=merged_config,
            )
            return instance
        except Exception as e:
            raise ValueError(f"Cannot create strategy instance '{name}': {e}")

    def list_all(self) -> list[str]:
        """List all registered strategy names.
        
        Returns:
            List of all strategy names.
        """
        return list(self._strategies.keys())
    
    def get_all_strategies(self) -> list[StrategyMetadata]:
        """Get all registered strategies with metadata.
        
        This method is used by the backtest engine to discover available strategies.
        
        Returns:
            List of StrategyMetadata for all registered strategies.
        """
        return list(self._strategies.values())

    def get_metadata(self, name: str) -> Optional[StrategyMetadata]:
        """Get strategy metadata.
        
        Args:
            name: Strategy name.
            
        Returns:
            Strategy metadata or None.
        """
        return self._strategies.get(name)
    
    def get_strategy_info(self, name: str) -> Optional[dict[str, Any]]:
        """Get strategy information including metadata, version, and parameters.
        
        Args:
            name: Strategy name.
            
        Returns:
            Dictionary with strategy info or None if not found.
        """
        metadata = self.get(name)
        if not metadata:
            return None
        
        return {
            "name": metadata.name,
            "version": metadata.version,
            "description": metadata.description,
            "tags": metadata.tags,
            "parameters": metadata.get_parameters(),
            "is_stateful": metadata.strategy_class().is_stateful if hasattr(metadata.strategy_class(), 'is_stateful') else False,
        }

    def unregister(self, name: str, reason: Optional[str] = None) -> bool:
        """Unregister a strategy.
        
        Args:
            name: Strategy name.
            reason: Optional reason for unregistration.
            
        Returns:
            True if strategy was removed, False if not found.
        """
        if name in self._strategies:
            # Get version before deletion
            version = self._strategies[name].version
            
            del self._strategies[name]
            
            # Track unregistration
            lifecycle_tracker = _get_lifecycle_tracker()
            if lifecycle_tracker:
                try:
                    from polytrader.signals.polymarket.strategy_lifecycle import LifecycleEvent, LifecycleEventType
                    lifecycle_tracker.record_event(LifecycleEvent(
                        strategy_name=name,
                        strategy_version=version,
                        event_type=LifecycleEventType.UNREGISTERED,
                        success=True,
                        error_message=reason,
                        triggered_by="strategy_registry",
                    ))
                except Exception as e:
                    logger.warning("failed_to_track_unregistration", error=str(e))
            
            logger.info("strategy_unregistered", strategy_name=name, reason=reason)
            return True
        return False
