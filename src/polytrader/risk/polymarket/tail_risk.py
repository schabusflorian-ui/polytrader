"""
Tail risk measurement and management.

Implements Value at Risk (VaR) and Conditional VaR (CVaR) calculations
as recommended by Nassim Taleb for protecting against black swan events.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Position

logger = get_logger(__name__)


@dataclass
class TailRiskMetrics:
    """Tail risk metrics for portfolio."""

    var_95: Decimal
    """Value at Risk at 95% confidence level.
    
    Maximum expected loss with 95% confidence over the time horizon.
    """

    var_99: Decimal
    """Value at Risk at 99% confidence level.
    
    Maximum expected loss with 99% confidence over the time horizon.
    """

    cvar_95: Decimal
    """Conditional VaR (Expected Shortfall) at 95% confidence.
    
    Average loss given that loss exceeds VaR_95.
    """

    cvar_99: Decimal
    """Conditional VaR (Expected Shortfall) at 99% confidence.
    
    Average loss given that loss exceeds VaR_99.
    """

    tail_index: float
    """Tail index (alpha parameter) for fat-tail distribution.
    
    Lower values indicate fatter tails (more extreme events).
    Typical range: 1.5 - 3.0 for financial markets.
    """

    max_loss_scenario: Decimal
    """Maximum loss in worst-case scenario."""

    tail_risk_ratio: float
    """Ratio of CVaR to VaR.
    
    Higher values indicate fatter tails (more extreme losses).
    """


class TailRiskCalculator:
    """Calculate tail risk metrics for portfolio.
    
    Implements:
    - Value at Risk (VaR)
    - Conditional VaR (CVaR/Expected Shortfall)
    - Tail index estimation
    - Fat-tail distribution modeling
    """

    def __init__(
        self,
        confidence_levels: list[float] = None,
        lookback_periods: int = 252,  # Trading days
        tail_index_method: str = "hill",
    ):
        """Initialize tail risk calculator.
        
        Args:
            confidence_levels: Confidence levels for VaR (default [0.95, 0.99]).
            lookback_periods: Number of periods to look back for historical data.
            tail_index_method: Method for estimating tail index ('hill' or 'pickands').
        """
        self.confidence_levels = confidence_levels or [0.95, 0.99]
        self.lookback_periods = lookback_periods
        self.tail_index_method = tail_index_method

    def calculate_tail_risk(
        self,
        positions: list[Position],
        historical_returns: pd.DataFrame,
        current_portfolio_value: Decimal,
    ) -> TailRiskMetrics:
        """Calculate tail risk metrics for portfolio.
        
        Args:
            positions: List of current positions.
            historical_returns: DataFrame with historical returns (columns: market_id, returns).
            current_portfolio_value: Current total portfolio value.
        
        Returns:
            TailRiskMetrics with VaR, CVaR, and tail index.
        """
        if not positions or historical_returns.empty:
            return self._empty_metrics()

        # Calculate portfolio returns
        portfolio_returns = self._calculate_portfolio_returns(positions, historical_returns)

        if len(portfolio_returns) == 0:
            return self._empty_metrics()

        # Calculate VaR and CVaR
        var_95 = self._calculate_var(portfolio_returns, 0.95)
        var_99 = self._calculate_var(portfolio_returns, 0.99)
        cvar_95 = self._calculate_cvar(portfolio_returns, 0.95)
        cvar_99 = self._calculate_cvar(portfolio_returns, 0.99)

        # Estimate tail index
        tail_index = self._estimate_tail_index(portfolio_returns)

        # Calculate maximum loss scenario
        max_loss = abs(min(portfolio_returns)) if len(portfolio_returns) > 0 else Decimal("0")

        # Calculate tail risk ratio
        tail_risk_ratio = float(cvar_95 / var_95) if var_95 != 0 else 0.0

        # Convert to absolute values (in currency)
        var_95_abs = abs(var_95 * current_portfolio_value)
        var_99_abs = abs(var_99 * current_portfolio_value)
        cvar_95_abs = abs(cvar_95 * current_portfolio_value)
        cvar_99_abs = abs(cvar_99 * current_portfolio_value)
        max_loss_abs = max_loss * current_portfolio_value

        logger.debug(
            "tail_risk_calculated",
            var_95=float(var_95_abs),
            var_99=float(var_99_abs),
            cvar_95=float(cvar_95_abs),
            cvar_99=float(cvar_99_abs),
            tail_index=tail_index,
            tail_risk_ratio=tail_risk_ratio,
        )

        return TailRiskMetrics(
            var_95=var_95_abs,
            var_99=var_99_abs,
            cvar_95=cvar_95_abs,
            cvar_99=cvar_99_abs,
            tail_index=tail_index,
            max_loss_scenario=max_loss_abs,
            tail_risk_ratio=tail_risk_ratio,
        )

    def _calculate_portfolio_returns(
        self, positions: list[Position], historical_returns: pd.DataFrame
    ) -> pd.Series:
        """Calculate portfolio returns from positions and historical data.
        
        Args:
            positions: List of positions.
            historical_returns: Historical returns DataFrame.
        
        Returns:
            Series of portfolio returns.
        """
        if historical_returns.empty:
            return pd.Series(dtype=float)

        # Get returns for each position's market
        portfolio_returns = []
        def _position_value(p):
            """Compute position market value from quantity * current_price."""
            if p.quantity and p.current_price:
                return float(p.quantity) * float(p.current_price)
            return 0.0

        total_value = sum(_position_value(p) for p in positions)

        if total_value == 0:
            return pd.Series(dtype=float)

        for position in positions:
            pos_value = _position_value(position)
            if not position.market_id or pos_value == 0:
                continue

            # Get returns for this market
            market_returns = historical_returns[
                historical_returns.get("market_id") == position.market_id
            ].get("returns", pd.Series(dtype=float))

            if len(market_returns) == 0:
                continue

            # Weight by position value
            weight = pos_value / total_value
            weighted_returns = market_returns * weight
            portfolio_returns.append(weighted_returns)

        if not portfolio_returns:
            return pd.Series(dtype=float)

        # Sum across positions
        portfolio_returns_df = pd.concat(portfolio_returns, axis=1).fillna(0)
        portfolio_returns_series = portfolio_returns_df.sum(axis=1)

        return portfolio_returns_series

    def _calculate_var(self, returns: pd.Series, confidence_level: float) -> Decimal:
        """Calculate Value at Risk.
        
        Args:
            returns: Series of returns.
            confidence_level: Confidence level (e.g., 0.95 for 95%).
        
        Returns:
            VaR as Decimal (negative value indicates loss).
        """
        if len(returns) == 0:
            return Decimal("0")

        percentile = (1 - confidence_level) * 100
        var = np.percentile(returns, percentile)

        return Decimal(str(var))

    def _calculate_cvar(self, returns: pd.Series, confidence_level: float) -> Decimal:
        """Calculate Conditional VaR (Expected Shortfall).
        
        Args:
            returns: Series of returns.
            confidence_level: Confidence level (e.g., 0.95 for 95%).
        
        Returns:
            CVaR as Decimal (negative value indicates loss).
        """
        if len(returns) == 0:
            return Decimal("0")

        var = float(self._calculate_var(returns, confidence_level))
        tail_returns = returns[returns <= var]

        if len(tail_returns) == 0:
            return Decimal(str(var))

        cvar = tail_returns.mean()
        return Decimal(str(cvar))

    def _estimate_tail_index(self, returns: pd.Series) -> float:
        """Estimate tail index (alpha parameter) using Hill estimator.
        
        Tail index measures the heaviness of tails. Lower values = fatter tails.
        
        Args:
            returns: Series of returns.
        
        Returns:
            Tail index (typically 1.5 - 3.0 for financial markets).
        """
        if len(returns) < 10:
            return 2.5  # Default moderate tail

        # Use absolute returns for tail estimation
        abs_returns = returns.abs().sort_values(ascending=False)

        # Use top 10% of returns for tail estimation
        k = max(10, int(len(abs_returns) * 0.1))
        tail_returns = abs_returns.head(k)

        if len(tail_returns) < 2:
            return 2.5

        # Hill estimator
        log_returns = np.log(tail_returns.values)
        if len(log_returns) < 2:
            return 2.5

        # Calculate Hill estimator
        hill_estimator = 1.0 / (np.mean(log_returns[:-1] - log_returns[-1]) + 1e-10)

        # Clamp to reasonable range
        tail_index = max(1.0, min(5.0, hill_estimator))

        return float(tail_index)

    def _empty_metrics(self) -> TailRiskMetrics:
        """Return empty metrics when no data available."""
        return TailRiskMetrics(
            var_95=Decimal("0"),
            var_99=Decimal("0"),
            cvar_95=Decimal("0"),
            cvar_99=Decimal("0"),
            tail_index=2.5,
            max_loss_scenario=Decimal("0"),
            tail_risk_ratio=1.0,
        )

    def check_tail_risk_limits(
        self,
        tail_risk: TailRiskMetrics,
        portfolio_value: Decimal,
        max_var_95_pct: float = 0.05,  # 5% of portfolio
        max_cvar_95_pct: float = 0.10,  # 10% of portfolio
    ) -> tuple[bool, list[str]]:
        """Check if tail risk exceeds limits.
        
        Args:
            tail_risk: Tail risk metrics.
            portfolio_value: Current portfolio value.
            max_var_95_pct: Maximum VaR as percentage of portfolio.
            max_cvar_95_pct: Maximum CVaR as percentage of portfolio.
        
        Returns:
            Tuple of (within_limits, violations).
        """
        violations = []

        var_95_pct = float(tail_risk.var_95 / portfolio_value) if portfolio_value > 0 else 0.0
        cvar_95_pct = float(tail_risk.cvar_95 / portfolio_value) if portfolio_value > 0 else 0.0

        if var_95_pct > max_var_95_pct:
            violations.append(
                f"VaR_95 ({var_95_pct:.2%}) exceeds limit ({max_var_95_pct:.2%})"
            )

        if cvar_95_pct > max_cvar_95_pct:
            violations.append(
                f"CVaR_95 ({cvar_95_pct:.2%}) exceeds limit ({max_cvar_95_pct:.2%})"
            )

        # Check tail index (fatter tails = lower index)
        if tail_risk.tail_index < 2.0:
            violations.append(
                f"Tail index ({tail_risk.tail_index:.2f}) indicates very fat tails (< 2.0)"
            )

        return len(violations) == 0, violations
