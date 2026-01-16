"""
Strategy registry for plugin-style strategy discovery and management.

Allows dynamic registration, discovery, and instantiation of strategies.
"""

from __future__ import annotations

from typing import Any, Optional, Type

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.market_conditions import MarketConditions
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


class StrategyMetadata:
    """Metadata about a registered strategy."""

    def __init__(
        self,
        strategy_class: Type[BaseStrategy],
        default_config: dict[str, Any],
        description: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ):
        """Initialize strategy metadata.
        
        Args:
            strategy_class: The strategy class.
            default_config: Default configuration for the strategy.
            description: Human-readable description.
            tags: Tags for categorization (e.g., ["trend", "momentum"]).
        """
        self.strategy_class = strategy_class
        self.default_config = default_config
        self.description = description or ""
        self.tags = tags or []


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
    ) -> None:
        """Register a strategy class.
        
        Args:
            strategy_class: Strategy class to register (must extend BaseStrategy).
            default_config: Default configuration for the strategy.
            description: Human-readable description.
            tags: Tags for categorization.
            name: Override strategy name (uses strategy.name() if not provided).
            
        Raises:
            ValueError: If strategy is already registered or invalid.
        """
        # Create a temporary instance to get the name
        try:
            temp_instance = strategy_class()
            strategy_name = name or temp_instance.name
        except Exception as e:
            raise ValueError(f"Cannot instantiate strategy to get name: {e}")

        if strategy_name in self._strategies:
            logger.warning(
                "strategy_already_registered",
                strategy_name=strategy_name,
                action="overwriting",
            )

        self._strategies[strategy_name] = StrategyMetadata(
            strategy_class=strategy_class,
            default_config=default_config or {},
            description=description,
            tags=tags or [],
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

            logger.debug(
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

    def get_metadata(self, name: str) -> Optional[StrategyMetadata]:
        """Get strategy metadata.
        
        Args:
            name: Strategy name.
            
        Returns:
            Strategy metadata or None.
        """
        return self._strategies.get(name)

    def unregister(self, name: str) -> bool:
        """Unregister a strategy.
        
        Args:
            name: Strategy name.
            
        Returns:
            True if strategy was removed, False if not found.
        """
        if name in self._strategies:
            del self._strategies[name]
            logger.info("strategy_unregistered", strategy_name=name)
            return True
        return False
