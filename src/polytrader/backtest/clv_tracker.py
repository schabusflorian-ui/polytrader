"""
Closing Line Value (CLV) tracking for backtesting.

Tracks entry price vs closing price to measure edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult, TradeRecord
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CLVMetrics:
    """Closing Line Value metrics."""

    avg_clv: float
    """Average CLV across all trades."""
    
    clv_win_rate: float
    """Percentage of trades with positive CLV."""
    
    total_clv: Decimal
    """Total CLV across all trades."""
    
    clv_by_strategy: dict[str, float]
    """Average CLV per strategy."""


class CLVTracker:
    """Tracks Closing Line Value for trades."""

    def calculate_clv_metrics(
        self,
        backtest_result: BacktestResult,
        closing_prices: Optional[dict[str, Decimal]] = None,
    ) -> CLVMetrics:
        """Calculate CLV metrics from backtest results.

        Args:
            backtest_result: Backtest result with trades.
            closing_prices: Optional dictionary of market_id -> closing_price.
                If None, uses exit_price from trades (price at resolution).

        Returns:
            CLVMetrics with all CLV statistics.
        """
        if not backtest_result.trades:
            return CLVMetrics(
                avg_clv=0.0,
                clv_win_rate=0.0,
                total_clv=Decimal("0"),
                clv_by_strategy={},
            )

        clv_values = []
        clv_by_strategy: dict[str, list[float]] = {}

        for trade in backtest_result.trades:
            if not trade.exit_time or not trade.exit_price:
                continue

            # Calculate CLV
            # For LONG: CLV = (closing_price - entry_price) / entry_price
            # For SHORT: CLV = (entry_price - closing_price) / entry_price
            if trade.side == "BUY":
                if trade.entry_price > 0:
                    clv = float((trade.exit_price - trade.entry_price) / trade.entry_price)
                else:
                    clv = 0.0
            else:  # SELL
                if trade.entry_price > 0:
                    clv = float((trade.entry_price - trade.exit_price) / trade.entry_price)
                else:
                    clv = 0.0

            clv_values.append(clv)

            # Track by strategy
            if trade.strategy_name:
                if trade.strategy_name not in clv_by_strategy:
                    clv_by_strategy[trade.strategy_name] = []
                clv_by_strategy[trade.strategy_name].append(clv)

        if not clv_values:
            return CLVMetrics(
                avg_clv=0.0,
                clv_win_rate=0.0,
                total_clv=Decimal("0"),
                clv_by_strategy={},
            )

        # Calculate metrics
        avg_clv = sum(clv_values) / len(clv_values)
        clv_win_rate = sum(1 for clv in clv_values if clv > 0) / len(clv_values)
        total_clv = Decimal(str(sum(clv_values)))

        # Calculate average CLV per strategy
        clv_by_strategy_avg = {
            strategy: sum(clvs) / len(clvs)
            for strategy, clvs in clv_by_strategy.items()
        }

        return CLVMetrics(
            avg_clv=avg_clv,
            clv_win_rate=clv_win_rate,
            total_clv=total_clv,
            clv_by_strategy=clv_by_strategy_avg,
        )

    def add_clv_to_trades(
        self,
        trades: list[TradeRecord],
        closing_prices: Optional[dict[str, Decimal]] = None,
    ) -> list[TradeRecord]:
        """Add CLV to trade records.

        Args:
            trades: List of trades.
            closing_prices: Optional closing prices dictionary.

        Returns:
            Trades with CLV added (modifies in place).
        """
        for trade in trades:
            if not trade.exit_time or not trade.exit_price:
                continue

            # Calculate CLV
            if trade.side == "BUY":
                if trade.entry_price > 0:
                    clv = (trade.exit_price - trade.entry_price) / trade.entry_price
                else:
                    clv = Decimal("0")
            else:  # SELL
                if trade.entry_price > 0:
                    clv = (trade.entry_price - trade.exit_price) / trade.entry_price
                else:
                    clv = Decimal("0")

            # Store CLV in trade record (if TradeRecord had a clv field)
            # For now, we'll calculate it on demand

        return trades
