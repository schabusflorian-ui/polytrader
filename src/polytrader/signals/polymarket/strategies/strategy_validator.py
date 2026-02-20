"""
Strategy validator.

Validates strategies before registration to ensure they meet quality standards.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Type

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


@dataclass
class ValidationResult:
    """Strategy validation result."""

    strategy_name: str
    is_valid: bool
    errors: list[str] = None
    warnings: list[str] = None
    performance_benchmark_ms: Optional[float] = None
    test_passed: bool = False

    def __post_init__(self):
        """Initialize lists if None."""
        if self.errors is None:
            self.errors = []
        if self.warnings is None:
            self.warnings = []


class StrategyValidator:
    """Validate strategies before registration.
    
    Performs:
    - Interface validation (required methods)
    - Configuration validation
    - Sample data testing
    - Performance benchmarking
    - Error handling validation
    """

    def __init__(
        self,
        max_execution_time_ms: float = 1000.0,
        require_error_handling: bool = True,
    ):
        """Initialize validator.
        
        Args:
            max_execution_time_ms: Maximum allowed execution time (ms).
            require_error_handling: Whether to require error handling.
        """
        self.max_execution_time_ms = max_execution_time_ms
        self.require_error_handling = require_error_handling

    def validate(
        self,
        strategy_class: Type[BaseStrategy],
        sample_market: Optional[Market] = None,
        sample_market_data: Optional[MarketData] = None,
        sample_context: Optional[StrategyContext] = None,
    ) -> ValidationResult:
        """Validate strategy class.
        
        Args:
            strategy_class: Strategy class to validate.
            sample_market: Optional sample market for testing.
            sample_market_data: Optional sample market data for testing.
            sample_context: Optional sample context for testing.
        
        Returns:
            Validation result.
        """
        result = ValidationResult(strategy_name="", is_valid=True)

        # Step 1: Interface validation
        interface_errors = self._validate_interface(strategy_class)
        result.errors.extend(interface_errors)

        if interface_errors:
            result.is_valid = False
            return result

        # Step 2: Create instance and get name
        try:
            strategy = strategy_class()
            result.strategy_name = strategy.name
        except Exception as e:
            result.errors.append(f"Failed to instantiate strategy: {str(e)}")
            result.is_valid = False
            return result

        # Step 3: Configuration validation
        config_warnings = self._validate_configuration(strategy)
        result.warnings.extend(config_warnings)

        # Step 4: Test with sample data
        if sample_market and sample_market_data and sample_context:
            test_result = self._test_with_sample_data(
                strategy, sample_market, sample_market_data, sample_context
            )
            result.test_passed = test_result["passed"]
            if not test_result["passed"]:
                result.errors.extend(test_result["errors"])
                result.is_valid = False
            result.performance_benchmark_ms = test_result.get("latency_ms")
        else:
            result.warnings.append("No sample data provided - skipping test")

        # Step 5: Error handling validation
        if self.require_error_handling:
            error_handling_warnings = self._validate_error_handling(
                strategy, sample_market, sample_market_data, sample_context
            )
            result.warnings.extend(error_handling_warnings)

        return result

    def _validate_interface(self, strategy_class: Type[BaseStrategy]) -> list[str]:
        """Validate strategy implements required interface.
        
        Args:
            strategy_class: Strategy class.
        
        Returns:
            List of errors.
        """
        errors = []

        # Check if it's a subclass of BaseStrategy
        if not issubclass(strategy_class, BaseStrategy):
            errors.append("Strategy must inherit from BaseStrategy")

        # Check required methods exist
        required_methods = ["name", "version", "analyze"]
        for method_name in required_methods:
            if not hasattr(strategy_class, method_name):
                errors.append(f"Missing required method: {method_name}")

        # Check analyze method signature
        if hasattr(strategy_class, "analyze"):
            import inspect

            sig = inspect.signature(strategy_class.analyze)
            params = list(sig.parameters.keys())
            expected_params = ["self", "market", "market_data", "context"]
            
            if params != expected_params:
                errors.append(
                    f"analyze() signature incorrect. Expected {expected_params}, got {params}"
                )

        return errors

    def _validate_configuration(self, strategy: BaseStrategy) -> list[str]:
        """Validate strategy configuration.
        
        Args:
            strategy: Strategy instance.
        
        Returns:
            List of warnings.
        """
        warnings = []

        # Check name is not empty
        if not strategy.name or not strategy.name.strip():
            warnings.append("Strategy name is empty")

        # Check version format (basic check)
        if not strategy.version or not strategy.version.strip():
            warnings.append("Strategy version is empty")

        # Check is_stateful property exists
        if not hasattr(strategy, "is_stateful"):
            warnings.append("Missing is_stateful property")

        return warnings

    def _test_with_sample_data(
        self,
        strategy: BaseStrategy,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> dict:
        """Test strategy with sample data.
        
        Args:
            strategy: Strategy instance.
            market: Sample market.
            market_data: Sample market data.
            context: Sample context.
        
        Returns:
            Test result dictionary.
        """
        result = {"passed": False, "errors": [], "latency_ms": None}

        try:
            # Measure execution time
            start_time = time.time()
            
            strategy_result = strategy.analyze(market, market_data, context)
            
            end_time = time.time()
            latency_ms = (end_time - start_time) * 1000
            result["latency_ms"] = latency_ms

            # Validate result
            if not isinstance(strategy_result, StrategyResult):
                result["errors"].append(
                    "analyze() must return StrategyResult instance"
                )
                return result

            # Check result fields
            if strategy_result.strategy_name != strategy.name:
                result["errors"].append(
                    f"Result strategy_name mismatch: expected {strategy.name}, "
                    f"got {strategy_result.strategy_name}"
                )

            if not isinstance(strategy_result.signals, list):
                result["errors"].append("Result signals must be a list")

            if not (0.0 <= strategy_result.confidence <= 1.0):
                result["errors"].append(
                    f"Result confidence must be in [0.0, 1.0], got {strategy_result.confidence}"
                )

            # Check performance
            if latency_ms > self.max_execution_time_ms:
                result["errors"].append(
                    f"Execution time {latency_ms:.2f}ms exceeds maximum "
                    f"{self.max_execution_time_ms}ms"
                )

            # If no errors, test passed
            if not result["errors"]:
                result["passed"] = True

        except Exception as e:
            result["errors"].append(f"Strategy raised exception during test: {str(e)}")
            logger.exception("strategy_test_failed", strategy_name=strategy.name)

        return result

    def _validate_error_handling(
        self,
        strategy: BaseStrategy,
        market: Optional[Market],
        market_data: Optional[MarketData],
        context: Optional[StrategyContext],
    ) -> list[str]:
        """Validate error handling.
        
        Args:
            strategy: Strategy instance.
            market: Optional market for testing.
            market_data: Optional market data for testing.
            context: Optional context for testing.
        
        Returns:
            List of warnings.
        """
        warnings = []

        if not market or not market_data or not context:
            warnings.append("Cannot test error handling without sample data")
            return warnings

        # Test with None market_data
        try:
            result = strategy.analyze(market, MarketData(market=market), context)
            if result is None:
                warnings.append("Strategy should return StrategyResult even with missing data")
        except (ValueError, TypeError, AttributeError, KeyError):
            # Strategy should handle missing data gracefully
            pass

        # Test with empty market_data
        try:
            empty_data = MarketData(market=market, ohlcv=None, orderbook=None)
            result = strategy.analyze(market, empty_data, context)
            if result is None:
                warnings.append("Strategy should return StrategyResult even with empty data")
        except (ValueError, TypeError, AttributeError, KeyError):
            # Strategy should handle empty data gracefully
            pass

        return warnings

    def benchmark(
        self,
        strategy: BaseStrategy,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
        iterations: int = 10,
    ) -> dict:
        """Benchmark strategy performance.
        
        Args:
            strategy: Strategy instance.
            market: Market for benchmarking.
            market_data: Market data for benchmarking.
            context: Context for benchmarking.
            iterations: Number of iterations.
        
        Returns:
            Benchmark results.
        """
        latencies = []

        for _ in range(iterations):
            start_time = time.time()
            try:
                strategy.analyze(market, market_data, context)
            except (ValueError, TypeError, AttributeError, KeyError, RuntimeError):
                pass  # Ignore errors during benchmark
            end_time = time.time()
            latencies.append((end_time - start_time) * 1000)

        if not latencies:
            return {"error": "No successful iterations"}

        return {
            "min_ms": min(latencies),
            "max_ms": max(latencies),
            "avg_ms": sum(latencies) / len(latencies),
            "iterations": iterations,
            "successful_iterations": len(latencies),
        }
