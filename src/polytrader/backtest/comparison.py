"""
Strategy comparison for backtest results.

Enables side-by-side comparison of multiple strategy backtest results.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class StrategyComparison:
    """Comparison of multiple backtest results."""

    results: list[BacktestResult]
    """List of backtest results to compare."""
    
    comparison_metrics: dict[str, dict[str, float]] = field(default_factory=dict)
    """Metric name -> strategy name -> metric value."""
    
    rankings: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    """Metric name -> list of (strategy_name, value) tuples, sorted by value."""

    def __post_init__(self):
        """Calculate comparison metrics and rankings."""
        if not self.results:
            return

        # Extract strategy names
        strategy_names = [
            r.strategies_tested[0] if r.strategies_tested else f"Strategy_{i}"
            for i, r in enumerate(self.results)
        ]

        # Define metrics to compare
        metrics = {
            "total_return_pct": lambda r: r.total_return_pct,
            "sharpe_ratio": lambda r: r.sharpe_ratio,
            "sortino_ratio": lambda r: r.sortino_ratio,
            "max_drawdown_pct": lambda r: r.max_drawdown_pct,
            "win_rate": lambda r: r.win_rate,
            "profit_factor": lambda r: r.profit_factor,
            "calmar_ratio": lambda r: r.calmar_ratio,
            "total_trades": lambda r: float(r.total_trades),
            "avg_kelly_fraction": lambda r: float(r.avg_kelly_fraction),
            "kelly_utilization": lambda r: r.kelly_utilization,
            "avg_clv": lambda r: r.avg_clv,
            "resolutions_processed": lambda r: float(r.resolutions_processed),
        }

        # Calculate metrics for each strategy
        for metric_name, metric_func in metrics.items():
            self.comparison_metrics[metric_name] = {}
            values = []
            
            for i, result in enumerate(self.results):
                try:
                    value = metric_func(result)
                    strategy_name = strategy_names[i]
                    self.comparison_metrics[metric_name][strategy_name] = value
                    values.append((strategy_name, value))
                except (AttributeError, TypeError, ZeroDivisionError) as e:
                    logger.debug(
                        "metric_calculation_failed",
                        metric=metric_name,
                        strategy=strategy_names[i],
                        error=str(e),
                    )
                    continue

            # Sort by value (descending for most metrics, ascending for drawdown)
            if metric_name in ["max_drawdown_pct"]:
                values.sort(key=lambda x: x[1])  # Ascending (lower is better)
            else:
                values.sort(key=lambda x: x[1], reverse=True)  # Descending (higher is better)

            self.rankings[metric_name] = values

    def get_best_strategy(self, metric: str = "sharpe_ratio") -> Optional[tuple[str, float]]:
        """Get the best strategy for a given metric.

        Args:
            metric: Metric name to rank by.

        Returns:
            Tuple of (strategy_name, value) or None if no results.
        """
        if metric not in self.rankings or not self.rankings[metric]:
            return None

        return self.rankings[metric][0]

    def get_rank(self, strategy_name: str, metric: str = "sharpe_ratio") -> Optional[int]:
        """Get rank of a strategy for a given metric.

        Args:
            strategy_name: Strategy name.
            metric: Metric name.

        Returns:
            Rank (1-based) or None if not found.
        """
        if metric not in self.rankings:
            return None

        for rank, (name, _) in enumerate(self.rankings[metric], start=1):
            if name == strategy_name:
                return rank

        return None

    def get_summary(self) -> dict[str, any]:
        """Get summary of comparison.

        Returns:
            Dictionary with summary statistics.
        """
        if not self.results:
            return {}

        summary = {
            "num_strategies": len(self.results),
            "best_by_sharpe": self.get_best_strategy("sharpe_ratio"),
            "best_by_return": self.get_best_strategy("total_return_pct"),
            "best_by_drawdown": self.get_best_strategy("max_drawdown_pct"),
            "metrics_compared": list(self.comparison_metrics.keys()),
        }

        return summary


def compare_strategies(results: list[BacktestResult]) -> StrategyComparison:
    """Compare multiple backtest results.

    Args:
        results: List of BacktestResult objects to compare.

    Returns:
        StrategyComparison object.
    """
    return StrategyComparison(results=results)
