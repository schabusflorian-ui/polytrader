"""
A/B Test Manager for strategy variant testing.

Systematically tests strategy variants with statistical rigor, tracks performance
separately, and promotes winning variants.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger
from polytrader.orchestration.live_performance_monitor import LivePerformanceMonitor
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


class ABTestStatus(Enum):
    """Status of an A/B test."""
    
    RUNNING = "running"
    """Test is currently running."""
    
    COMPLETED = "completed"
    """Test completed with conclusion."""
    
    CANCELLED = "cancelled"
    """Test was cancelled."""


class ABTestDecision(Enum):
    """Decision from A/B test evaluation."""
    
    PROMOTE_VARIANT = "promote_variant"
    """Variant performs significantly better, promote it."""
    
    KEEP_CONTROL = "keep_control"
    """Control performs better or no significant difference."""
    
    CONTINUE_TESTING = "continue_testing"
    """Not enough data yet, continue testing."""
    
    INCONCLUSIVE = "inconclusive"
    """Test completed but results inconclusive."""


@dataclass
class StrategyVariant:
    """Represents a variant of a base strategy."""
    
    base_strategy_name: str
    """Name of base strategy."""
    
    variant_name: str
    """Unique name for this variant."""
    
    variant_params: dict[str, Any]
    """Parameters that differ from base."""
    
    strategy_instance: BaseStrategy
    """Actual strategy instance."""
    
    test_id: str
    """ID of the A/B test this variant belongs to."""


@dataclass
class ABTest:
    """Represents an A/B test comparing control vs variant."""
    
    test_id: str
    """Unique test ID."""
    
    control_strategy_name: str
    """Name of control (base) strategy."""
    
    variant_strategy_name: str
    """Name of variant strategy."""
    
    variant_params: dict[str, Any]
    """Parameter changes in variant."""
    
    test_allocation: float
    """Fraction of traffic allocated to variant (0.0-1.0)."""
    
    min_samples: int
    """Minimum number of samples before evaluation."""
    
    significance_level: float
    """Significance level for statistical tests (typically 0.05)."""
    
    status: ABTestStatus = ABTestStatus.RUNNING
    """Current status of test."""
    
    # Results
    control_trades: int = 0
    """Number of trades from control."""
    
    variant_trades: int = 0
    """Number of trades from variant."""
    
    control_metrics: dict[str, float] = field(default_factory=dict)
    """Performance metrics for control."""
    
    variant_metrics: dict[str, float] = field(default_factory=dict)
    """Performance metrics for variant."""
    
    p_value: Optional[float] = None
    """P-value from significance test."""
    
    winner: Optional[str] = None
    """Winner of the test ('control', 'variant', or None)."""
    
    decision: Optional[ABTestDecision] = None
    """Final decision from test."""
    
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When test started."""
    
    ended_at: Optional[datetime] = None
    """When test ended."""


class ABTestManager:
    """
    Manages A/B tests for strategy variants.
    
    Features:
    - Creates and tracks strategy variants
    - Allocates test traffic between control and variant
    - Tracks performance separately
    - Computes statistical significance
    - Promotes winning variants automatically
    
    Example:
        ```python
        manager = ABTestManager(
            monitor=LivePerformanceMonitor(),
            database=database,
        )
        
        # Create a test
        test = manager.create_test(
            base_strategy=my_strategy,
            variant_params={"lookback_period": 30},  # Test longer lookback
            test_allocation=0.2,  # 20% to variant
        )
        
        # Later, evaluate the test
        decision = manager.evaluate_test(test.test_id)
        
        if decision == ABTestDecision.PROMOTE_VARIANT:
            manager.promote_variant(test.test_id)
        ```
    """
    
    def __init__(
        self,
        monitor: LivePerformanceMonitor,
        database=None,
        max_concurrent_tests: int = 3,
    ):
        """Initialize A/B test manager.
        
        Args:
            monitor: LivePerformanceMonitor for tracking performance.
            database: Database for persistence.
            max_concurrent_tests: Maximum number of concurrent tests.
        """
        self.monitor = monitor
        self.database = database
        self.max_concurrent_tests = max_concurrent_tests
        
        # Active tests: test_id -> ABTest
        self.active_tests: dict[str, ABTest] = {}
        
        # Completed tests: test_id -> ABTest
        self.completed_tests: dict[str, ABTest] = {}
        
        # Variant registry: variant_name -> StrategyVariant
        self.variants: dict[str, StrategyVariant] = {}
        
        logger.info(
            "ab_test_manager_initialized",
            max_concurrent=max_concurrent_tests,
        )
    
    def create_test(
        self,
        base_strategy: BaseStrategy,
        variant_params: dict[str, Any],
        test_allocation: float = 0.2,
        min_samples: int = 100,
        significance_level: float = 0.05,
    ) -> ABTest:
        """Create a new A/B test.
        
        Args:
            base_strategy: Base strategy (control).
            variant_params: Parameters to change for variant.
            test_allocation: Fraction of traffic for variant (0.0-1.0).
            min_samples: Minimum samples before evaluation.
            significance_level: Significance level for tests.
        
        Returns:
            ABTest object.
        
        Raises:
            ValueError: If max concurrent tests reached.
        """
        # Check concurrent test limit
        if len(self.active_tests) >= self.max_concurrent_tests:
            raise ValueError(
                f"Maximum concurrent tests ({self.max_concurrent_tests}) reached"
            )
        
        # Generate test ID
        test_id = str(uuid.uuid4())[:8]
        
        # Create variant name
        variant_name = f"{base_strategy.name}_variant_{test_id}"
        
        # Create variant strategy instance
        variant_strategy = self._create_variant_strategy(
            base_strategy,
            variant_params,
            variant_name,
        )
        
        # Create ABTest
        test = ABTest(
            test_id=test_id,
            control_strategy_name=base_strategy.name,
            variant_strategy_name=variant_name,
            variant_params=variant_params,
            test_allocation=test_allocation,
            min_samples=min_samples,
            significance_level=significance_level,
        )
        
        # Register variant
        self.variants[variant_name] = StrategyVariant(
            base_strategy_name=base_strategy.name,
            variant_name=variant_name,
            variant_params=variant_params,
            strategy_instance=variant_strategy,
            test_id=test_id,
        )
        
        # Register test
        self.active_tests[test_id] = test
        
        # Persist to database
        if self.database:
            self._save_test_to_db(test)
        
        logger.info(
            "ab_test_created",
            test_id=test_id,
            control=base_strategy.name,
            variant=variant_name,
            variant_params=variant_params,
            allocation=test_allocation,
        )
        
        return test
    
    def _create_variant_strategy(
        self,
        base_strategy: BaseStrategy,
        variant_params: dict[str, Any],
        variant_name: str,
    ) -> BaseStrategy:
        """Create variant strategy with modified parameters.
        
        Args:
            base_strategy: Base strategy.
            variant_params: Parameters to modify.
            variant_name: Name for variant.
        
        Returns:
            New strategy instance with modified parameters.
        """
        # Get strategy class
        strategy_class = type(base_strategy)
        
        # Get current parameters
        current_params = {}
        for param_name in variant_params.keys():
            if hasattr(base_strategy, param_name):
                current_params[param_name] = getattr(base_strategy, param_name)
        
        # Merge with variant params
        new_params = {**current_params, **variant_params}
        
        # Create new instance
        try:
            variant = strategy_class(**new_params)
            
            # Override name
            variant._variant_name = variant_name
            
            return variant
        except Exception as e:
            logger.error(
                "variant_creation_failed",
                base_strategy=base_strategy.name,
                variant_params=variant_params,
                error=str(e),
            )
            raise
    
    def should_use_variant(self, test_id: str) -> bool:
        """Determine if variant should be used for next trade.
        
        Uses random allocation based on test_allocation.
        
        Args:
            test_id: Test ID.
        
        Returns:
            True if variant should be used, False for control.
        """
        test = self.active_tests.get(test_id)
        if not test:
            return False
        
        # Random allocation
        return np.random.random() < test.test_allocation
    
    def evaluate_test(self, test_id: str) -> ABTestDecision:
        """Evaluate A/B test and make decision.
        
        Args:
            test_id: Test ID.
        
        Returns:
            ABTestDecision indicating what to do.
        """
        test = self.active_tests.get(test_id)
        if not test:
            logger.error("test_not_found", test_id=test_id)
            return ABTestDecision.INCONCLUSIVE
        
        # Get performance metrics
        control_perf = self.monitor.get_performance_window(
            test.control_strategy_name,
            window_seconds=604800,  # 7 days
        )
        variant_perf = self.monitor.get_performance_window(
            test.variant_strategy_name,
            window_seconds=604800,  # 7 days
        )
        
        if not control_perf or not variant_perf:
            logger.warning(
                "insufficient_performance_data",
                test_id=test_id,
            )
            return ABTestDecision.CONTINUE_TESTING
        
        # Update test metrics
        test.control_trades = control_perf.total_trades
        test.variant_trades = variant_perf.total_trades
        test.control_metrics = {
            "sharpe": control_perf.sharpe_ratio,
            "win_rate": control_perf.win_rate,
            "pnl": float(control_perf.total_pnl),
            "drawdown": control_perf.max_drawdown,
        }
        test.variant_metrics = {
            "sharpe": variant_perf.sharpe_ratio,
            "win_rate": variant_perf.win_rate,
            "pnl": float(variant_perf.total_pnl),
            "drawdown": variant_perf.max_drawdown,
        }
        
        # Check if we have minimum samples
        total_samples = test.control_trades + test.variant_trades
        if total_samples < test.min_samples:
            logger.info(
                "test_needs_more_samples",
                test_id=test_id,
                current_samples=total_samples,
                required=test.min_samples,
            )
            return ABTestDecision.CONTINUE_TESTING
        
        # Perform statistical significance test
        # Use t-test on returns
        if len(control_perf.returns) < 2 or len(variant_perf.returns) < 2:
            return ABTestDecision.CONTINUE_TESTING
        
        t_stat, p_value = stats.ttest_ind(
            variant_perf.returns,
            control_perf.returns,
            equal_var=False,  # Welch's t-test
        )
        
        test.p_value = p_value
        
        # Make decision
        if p_value < test.significance_level:
            # Statistically significant difference
            if test.variant_metrics["sharpe"] > test.control_metrics["sharpe"]:
                test.winner = "variant"
                test.decision = ABTestDecision.PROMOTE_VARIANT
                logger.info(
                    "variant_wins",
                    test_id=test_id,
                    variant_sharpe=test.variant_metrics["sharpe"],
                    control_sharpe=test.control_metrics["sharpe"],
                    p_value=p_value,
                )
            else:
                test.winner = "control"
                test.decision = ABTestDecision.KEEP_CONTROL
                logger.info(
                    "control_wins",
                    test_id=test_id,
                    control_sharpe=test.control_metrics["sharpe"],
                    variant_sharpe=test.variant_metrics["sharpe"],
                    p_value=p_value,
                )
        else:
            # No significant difference
            test.decision = ABTestDecision.INCONCLUSIVE
            logger.info(
                "test_inconclusive",
                test_id=test_id,
                p_value=p_value,
                significance_level=test.significance_level,
            )
        
        return test.decision
    
    def promote_variant(self, test_id: str) -> bool:
        """Promote variant to replace control strategy.
        
        Args:
            test_id: Test ID.
        
        Returns:
            True if promoted successfully.
        """
        test = self.active_tests.get(test_id)
        if not test:
            logger.error("test_not_found", test_id=test_id)
            return False
        
        if test.decision != ABTestDecision.PROMOTE_VARIANT:
            logger.warning(
                "cannot_promote_variant",
                test_id=test_id,
                decision=test.decision,
            )
            return False
        
        # Get variant
        variant = self.variants.get(test.variant_strategy_name)
        if not variant:
            logger.error("variant_not_found", variant_name=test.variant_strategy_name)
            return False
        
        # Update base strategy with variant parameters
        # (In practice, this would update the strategy registry)
        logger.info(
            "variant_promoted",
            test_id=test_id,
            base_strategy=test.control_strategy_name,
            variant_params=test.variant_params,
        )
        
        # Complete the test
        test.status = ABTestStatus.COMPLETED
        test.ended_at = datetime.now(timezone.utc)
        
        # Move to completed
        self.completed_tests[test_id] = test
        del self.active_tests[test_id]
        
        # Persist
        if self.database:
            self._update_test_in_db(test)
        
        return True
    
    def cancel_test(self, test_id: str) -> bool:
        """Cancel an active test.
        
        Args:
            test_id: Test ID.
        
        Returns:
            True if cancelled successfully.
        """
        test = self.active_tests.get(test_id)
        if not test:
            logger.error("test_not_found", test_id=test_id)
            return False
        
        test.status = ABTestStatus.CANCELLED
        test.ended_at = datetime.now(timezone.utc)
        
        # Move to completed
        self.completed_tests[test_id] = test
        del self.active_tests[test_id]
        
        # Remove variant
        if test.variant_strategy_name in self.variants:
            del self.variants[test.variant_strategy_name]
        
        logger.info("test_cancelled", test_id=test_id)
        
        # Persist
        if self.database:
            self._update_test_in_db(test)
        
        return True
    
    def get_test(self, test_id: str) -> Optional[ABTest]:
        """Get test by ID.
        
        Args:
            test_id: Test ID.
        
        Returns:
            ABTest object or None if not found.
        """
        return self.active_tests.get(test_id) or self.completed_tests.get(test_id)
    
    def get_active_tests(self) -> list[ABTest]:
        """Get all active tests.
        
        Returns:
            List of active ABTest objects.
        """
        return list(self.active_tests.values())
    
    def _save_test_to_db(self, test: ABTest) -> None:
        """Save test to database.
        
        Args:
            test: ABTest to save.
        """
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                import json
                
                session.execute(
                    """
                    INSERT INTO ab_tests (
                        test_id, base_strategy_name, variant_strategy_name,
                        variant_params, test_allocation, status,
                        min_samples, significance_level, started_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        test.test_id,
                        test.control_strategy_name,
                        test.variant_strategy_name,
                        json.dumps(test.variant_params),
                        test.test_allocation,
                        test.status.value,
                        test.min_samples,
                        test.significance_level,
                        test.started_at,
                    ),
                )
                session.commit()
        except Exception as e:
            logger.error(
                "save_test_to_db_failed",
                test_id=test.test_id,
                error=str(e),
            )
    
    def _update_test_in_db(self, test: ABTest) -> None:
        """Update test in database.
        
        Args:
            test: ABTest to update.
        """
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                session.execute(
                    """
                    UPDATE ab_tests
                    SET status = ?, control_trades = ?, variant_trades = ?,
                        p_value = ?, winner = ?, ended_at = ?
                    WHERE test_id = ?
                    """,
                    (
                        test.status.value,
                        test.control_trades,
                        test.variant_trades,
                        test.p_value,
                        test.winner,
                        test.ended_at,
                        test.test_id,
                    ),
                )
                session.commit()
        except Exception as e:
            logger.error(
                "update_test_in_db_failed",
                test_id=test.test_id,
                error=str(e),
            )
