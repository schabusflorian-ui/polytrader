"""
Black swan event simulation for backtesting.

Simulates extreme market events to test strategy robustness.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Optional

import numpy as np

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


class BlackSwanEventType(str, Enum):
    """Types of black swan events."""

    MARKET_CLOSURE = "market_closure"
    """Market liquidity dries up completely."""
    
    VOLATILITY_SPIKE = "volatility_spike"
    """Extreme volatility spike (10x normal)."""
    
    CORRELATION_BREAKDOWN = "correlation_breakdown"
    """Uncorrelated markets become highly correlated."""
    
    SEQUENTIAL_FAILURE = "sequential_failure"
    """Cascade of market failures."""
    
    LIQUIDITY_CRISIS = "liquidity_crisis"
    """Liquidity dries up across all markets."""


@dataclass
class BlackSwanEvent:
    """A black swan event configuration."""

    event_type: BlackSwanEventType
    start_time: datetime
    duration: timedelta
    severity: float = 1.0
    """Severity multiplier (1.0 = normal, 10.0 = extreme)."""
    
    affected_markets: Optional[list[str]] = None
    """List of market IDs affected (None = all markets)."""


@dataclass
class BlackSwanTestResult:
    """Results from black swan stress test."""

    original_result: BacktestResult
    stress_results: dict[BlackSwanEventType, BacktestResult] = None
    """Results for each event type."""
    
    worst_case_result: Optional[BacktestResult] = None
    """Worst case scenario result."""
    
    survival_rate: float = 0.0
    """Percentage of scenarios where strategy survived (didn't go bankrupt)."""


class BlackSwanSimulator:
    """Simulates black swan events in backtests."""

    def __init__(self, engine: BacktestEngine) -> None:
        """Initialize black swan simulator.

        Args:
            engine: BacktestEngine instance.
        """
        self.engine = engine

    def run_stress_test(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        events: Optional[list[BlackSwanEvent]] = None,
    ) -> BlackSwanTestResult:
        """Run backtest with black swan stress scenarios.

        Args:
            strategies: List of strategies to test.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            events: List of black swan events to simulate.
                If None, generates default stress scenarios.

        Returns:
            BlackSwanTestResult with stress test results.
        """
        # Run original backtest
        logger.info("black_swan_stress_test_started")
        
        original_result = self.engine.run_backtest(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )

        # Generate default events if not provided
        if events is None:
            events = self._generate_default_events(start_date, end_date)

        # Run stress scenarios
        stress_results = {}
        for event in events:
            logger.info(
                "running_black_swan_scenario",
                event_type=event.event_type.value,
                start_time=event.start_time.isoformat(),
            )
            
            result = self._run_stress_scenario(
                strategies, start_date, end_date, initial_capital, event
            )
            stress_results[event.event_type] = result

        # Find worst case
        worst_case_result = min(
            stress_results.values(),
            key=lambda r: r.final_equity,
            default=original_result,
        )

        # Calculate survival rate
        all_results = [original_result] + list(stress_results.values())
        survival_count = sum(1 for r in all_results if r.final_equity > initial_capital * Decimal("0.1"))
        survival_rate = survival_count / len(all_results) if all_results else 0.0

        logger.info(
            "black_swan_stress_test_completed",
            survival_rate=survival_rate,
            worst_case_equity=str(worst_case_result.final_equity),
        )

        return BlackSwanTestResult(
            original_result=original_result,
            stress_results=stress_results,
            worst_case_result=worst_case_result,
            survival_rate=survival_rate,
        )

    def _generate_default_events(
        self, start_date: datetime, end_date: datetime
    ) -> list[BlackSwanEvent]:
        """Generate default black swan events for testing.

        Args:
            start_date: Backtest start date.
            end_date: Backtest end date.

        Returns:
            List of default black swan events.
        """
        duration = end_date - start_date
        mid_point = start_date + duration / 2

        events = [
            BlackSwanEvent(
                event_type=BlackSwanEventType.VOLATILITY_SPIKE,
                start_time=mid_point,
                duration=timedelta(days=1),
                severity=10.0,
            ),
            BlackSwanEvent(
                event_type=BlackSwanEventType.LIQUIDITY_CRISIS,
                start_time=mid_point,
                duration=timedelta(days=3),
                severity=5.0,
            ),
            BlackSwanEvent(
                event_type=BlackSwanEventType.CORRELATION_BREAKDOWN,
                start_time=mid_point,
                duration=timedelta(days=7),
                severity=3.0,
            ),
        ]

        return events

    def _run_stress_scenario(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        event: BlackSwanEvent,
    ) -> BacktestResult:
        """Run a single stress scenario.

        Args:
            strategies: List of strategies.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            event: Black swan event to simulate.

        Returns:
            BacktestResult with stress scenario results.
        """
        # Modify simulator config for stress scenario
        config = BacktestConfig(
            slippage_bps=self.engine.config.slippage_bps,
            fee_rate=self.engine.config.fee_rate,
            enable_slippage=True,
            enable_fees=True,
        )

        # Apply event-specific modifications
        if event.event_type == BlackSwanEventType.VOLATILITY_SPIKE:
            # Increase slippage dramatically during volatility spike
            config.slippage_bps = int(self.engine.config.slippage_bps * event.severity)
        elif event.event_type == BlackSwanEventType.LIQUIDITY_CRISIS:
            # Increase slippage and reduce available liquidity
            config.slippage_bps = int(self.engine.config.slippage_bps * event.severity)
            config.min_liquidity = self.engine.config.min_liquidity * Decimal(str(event.severity))
        elif event.event_type == BlackSwanEventType.CORRELATION_BREAKDOWN:
            # Markets move together (simulated by increased slippage)
            config.slippage_bps = int(self.engine.config.slippage_bps * event.severity)

        # Create temporary engine with modified config
        stress_engine = BacktestEngine(
            database=self.engine.database,
            config=config,
        )

        # Run backtest
        result = stress_engine.run_backtest(
            strategies=strategies,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )

        return result
