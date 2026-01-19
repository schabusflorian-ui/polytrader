"""
Tail risk analysis using Extreme Value Theory (EVT).

Calculates tail risk metrics including VaR, CVaR, and tail index.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

import numpy as np
import pandas as pd

from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TailRiskMetrics:
    """Tail risk metrics calculated using EVT."""

    tail_index: float
    """Measure of tail heaviness (higher = heavier tails)."""
    
    var_999: Decimal
    """Value at Risk at 99.9% level."""
    
    cvar_999: Decimal
    """Conditional VaR (Expected Shortfall) at 99.9% level."""
    
    extreme_drawdown_probability: float
    """Probability of >50% drawdown."""
    
    black_swan_exposure: Decimal
    """Expected loss in tail events (beyond 99th percentile)."""
    
    tail_ratio: float
    """Ratio of 95th percentile loss to 5th percentile loss."""


class TailRiskAnalyzer:
    """Analyzes tail risk using Extreme Value Theory."""

    def calculate_tail_risk_metrics(
        self,
        backtest_result: BacktestResult,
        confidence_level: float = 0.999,
    ) -> TailRiskMetrics:
        """Calculate tail risk metrics from backtest results.

        Args:
            backtest_result: Backtest result to analyze.
            confidence_level: Confidence level for VaR/CVaR (default 99.9%).

        Returns:
            TailRiskMetrics with all calculated metrics.
        """
        if not backtest_result.equity_curve or len(backtest_result.equity_curve) < 10:
            logger.warning("insufficient_data_for_tail_risk", message="Need at least 10 data points")
            return TailRiskMetrics(
                tail_index=0.0,
                var_999=Decimal("0"),
                cvar_999=Decimal("0"),
                extreme_drawdown_probability=0.0,
                black_swan_exposure=Decimal("0"),
                tail_ratio=0.0,
            )

        # Extract returns
        returns = self._extract_returns(backtest_result.equity_curve)
        
        if len(returns) < 10:
            return TailRiskMetrics(
                tail_index=0.0,
                var_999=Decimal("0"),
                cvar_999=Decimal("0"),
                extreme_drawdown_probability=0.0,
                black_swan_exposure=Decimal("0"),
                tail_ratio=0.0,
            )

        # Calculate tail index using EVT
        tail_index = self._calculate_tail_index(returns)

        # Calculate VaR and CVaR at high confidence level
        var_999, cvar_999 = self._calculate_extreme_var_cvar(
            returns, backtest_result.initial_capital, confidence_level
        )

        # Calculate extreme drawdown probability
        extreme_dd_prob = self._calculate_extreme_drawdown_probability(
            backtest_result.equity_curve, backtest_result.initial_capital
        )

        # Calculate black swan exposure
        black_swan_exposure = self._calculate_black_swan_exposure(
            returns, backtest_result.initial_capital
        )

        # Calculate tail ratio
        tail_ratio = self._calculate_tail_ratio(returns)

        return TailRiskMetrics(
            tail_index=tail_index,
            var_999=var_999,
            cvar_999=cvar_999,
            extreme_drawdown_probability=extreme_dd_prob,
            black_swan_exposure=black_swan_exposure,
            tail_ratio=tail_ratio,
        )

    def _extract_returns(
        self, equity_curve: list[tuple[datetime, Decimal]]
    ) -> list[float]:
        """Extract returns from equity curve.

        Args:
            equity_curve: Equity curve.

        Returns:
            List of returns.
        """
        if len(equity_curve) < 2:
            return []

        returns = []
        prev_equity = float(equity_curve[0][1])

        for _, equity in equity_curve[1:]:
            current_equity = float(equity)
            if prev_equity > 0:
                ret = (current_equity - prev_equity) / prev_equity
                returns.append(ret)
            prev_equity = current_equity

        return returns

    def _calculate_tail_index(self, returns: list[float]) -> float:
        """Calculate tail index using Hill estimator.

        Args:
            returns: List of returns.

        Returns:
            Tail index (higher = heavier tails).
        """
        if len(returns) < 20:
            return 0.0

        # Use negative returns for tail analysis
        negative_returns = [-r for r in returns if r < 0]
        
        if len(negative_returns) < 10:
            return 0.0

        # Sort in descending order
        sorted_returns = sorted(negative_returns, reverse=True)
        
        # Use top 10% for tail estimation
        k = max(5, len(sorted_returns) // 10)
        tail_returns = sorted_returns[:k]

        if not tail_returns or tail_returns[-1] <= 0:
            return 0.0

        # Hill estimator: 1/alpha = mean(log(x_i / x_k)) for i = 1 to k-1
        x_k = tail_returns[-1]
        if x_k <= 0:
            return 0.0

        log_ratios = [np.log(x / x_k) for x in tail_returns[:-1] if x > 0]
        
        if not log_ratios:
            return 0.0

        alpha_inv = np.mean(log_ratios)
        tail_index = 1.0 / alpha_inv if alpha_inv > 0 else 0.0

        return float(tail_index)

    def _calculate_extreme_var_cvar(
        self,
        returns: list[float],
        initial_capital: Decimal,
        confidence_level: float,
    ) -> tuple[Decimal, Decimal]:
        """Calculate VaR and CVaR at extreme confidence level.

        Args:
            returns: List of returns.
            initial_capital: Initial capital.
            confidence_level: Confidence level (e.g., 0.999 for 99.9%).

        Returns:
            Tuple of (VaR, CVaR).
        """
        if not returns:
            return Decimal("0"), Decimal("0")

        # Focus on negative returns
        negative_returns = [-r for r in returns if r < 0]
        
        if not negative_returns:
            return Decimal("0"), Decimal("0")

        # Calculate VaR (percentile of losses)
        var_percentile = (1 - confidence_level) * 100
        var_value = np.percentile(negative_returns, 100 - var_percentile)
        var = Decimal(str(var_value)) * initial_capital

        # Calculate CVaR (expected loss beyond VaR)
        threshold = var_value
        extreme_losses = [r for r in negative_returns if r >= threshold]
        
        if extreme_losses:
            cvar_value = np.mean(extreme_losses)
            cvar = Decimal(str(cvar_value)) * initial_capital
        else:
            cvar = var

        return var, cvar

    def _calculate_extreme_drawdown_probability(
        self,
        equity_curve: list[tuple[datetime, Decimal]],
        initial_capital: Decimal,
    ) -> float:
        """Calculate probability of extreme drawdown (>50%).

        Args:
            equity_curve: Equity curve.
            initial_capital: Initial capital.

        Returns:
            Probability of >50% drawdown.
        """
        if not equity_curve:
            return 0.0

        equities = [float(eq) for _, eq in equity_curve]
        
        if not equities:
            return 0.0

        # Calculate running maximum and drawdowns
        running_max = np.maximum.accumulate(equities)
        drawdowns = (running_max - equities) / running_max

        # Count periods with >50% drawdown
        # Use .any() or len() check for numpy array
        if len(drawdowns) == 0:
            return 0.0
        extreme_dd_count = np.sum(drawdowns > 0.5)
        
        return float(extreme_dd_count / len(drawdowns))

    def _calculate_black_swan_exposure(
        self,
        returns: list[float],
        initial_capital: Decimal,
    ) -> Decimal:
        """Calculate expected loss in black swan events (beyond 99th percentile).

        Args:
            returns: List of returns.
            initial_capital: Initial capital.

        Returns:
            Expected loss in tail events.
        """
        if not returns:
            return Decimal("0")

        # Focus on extreme negative returns (beyond 99th percentile)
        negative_returns = [-r for r in returns if r < 0]
        
        if len(negative_returns) < 10:
            return Decimal("0")

        threshold = np.percentile(negative_returns, 99)
        extreme_losses = [r for r in negative_returns if r >= threshold]

        if not extreme_losses:
            return Decimal("0")

        expected_loss = np.mean(extreme_losses)
        return Decimal(str(expected_loss)) * initial_capital

    def _calculate_tail_ratio(self, returns: list[float]) -> float:
        """Calculate tail ratio: (95th percentile loss) / (5th percentile loss).

        Args:
            returns: List of returns.

        Returns:
            Tail ratio.
        """
        if len(returns) < 20:
            return 0.0

        # Get percentiles
        p5 = np.percentile(returns, 5)
        p95 = np.percentile(returns, 95)

        if p5 == 0:
            return 0.0

        # Tail ratio: magnitude of 95th percentile loss / magnitude of 5th percentile loss
        # Higher ratio = more tail risk
        ratio = abs(p95) / abs(p5) if p5 < 0 else 0.0

        return float(ratio)
