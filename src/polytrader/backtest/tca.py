"""
Transaction Cost Analysis (TCA) for Backtesting.

Analyzes execution costs including spreads, slippage, market impact,
and provides cost attribution and optimization recommendations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Optional, Sequence

import numpy as np

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.backtest.results import TradeRecord

logger = get_logger(__name__)


@dataclass
class TradeExecutionCost:
    """Execution cost breakdown for a single trade."""

    trade_id: str
    gross_return: float
    """Return before costs."""
    
    net_return: float
    """Return after all costs."""
    
    total_cost: float
    """Total execution cost (% of notional)."""
    
    spread_cost: float
    """Bid-ask spread cost."""
    
    slippage_cost: float
    """Slippage (price movement during execution)."""
    
    market_impact_cost: float
    """Market impact (our order moving the price)."""
    
    fee_cost: float
    """Platform fees."""
    
    timing_cost: float
    """Delay cost (price moved while waiting to execute)."""


@dataclass
class TCAReport:
    """Transaction Cost Analysis report."""

    total_trades: int
    """Number of trades analyzed."""
    
    gross_return: float
    """Total gross return."""
    
    net_return: float
    """Total net return."""
    
    total_cost: float
    """Total cost as % of gross."""
    
    avg_cost_per_trade: float
    """Average cost per trade."""
    
    cost_breakdown: dict[str, float]
    """Breakdown by cost type."""
    
    cost_by_size: dict[str, float]
    """Cost by trade size bucket."""
    
    cost_by_liquidity: dict[str, float]
    """Cost by market liquidity tier."""
    
    breakeven_edge: float
    """Minimum edge to overcome costs."""
    
    trades_below_breakeven: int
    """Number of trades with edge < breakeven."""
    
    implementation_shortfall: float
    """Average implementation shortfall."""
    
    recommendations: list[str]


@dataclass
class ShortfallDecomposition:
    """Decomposition of implementation shortfall."""

    total_shortfall: float
    """Total implementation shortfall (%)."""
    
    delay_cost: float
    """Cost from execution delay (%)."""
    
    market_impact: float
    """Cost from market impact (%)."""
    
    spread_cost: float
    """Cost from spread (%)."""
    
    timing_cost: float
    """Cost from timing/opportunity (%)."""


class TransactionCostAnalyzer:
    """Analyze and optimize transaction costs.
    
    Provides detailed cost attribution and recommendations for
    reducing execution costs.
    """
    
    # Default cost estimates
    DEFAULT_SPREAD_PCT = 0.005  # 0.5% spread
    DEFAULT_FEE_PCT = 0.025  # 2.5% platform fee
    DEFAULT_SLIPPAGE_PCT = 0.002  # 0.2% slippage
    
    def __init__(
        self,
        base_fee_pct: float = 0.025,
        base_spread_pct: float = 0.005,
        impact_coefficient: float = 0.1,
    ):
        """Initialize TCA analyzer.
        
        Args:
            base_fee_pct: Base platform fee (fraction).
            base_spread_pct: Base spread estimate.
            impact_coefficient: Market impact coefficient.
        """
        self.base_fee_pct = base_fee_pct
        self.base_spread_pct = base_spread_pct
        self.impact_coefficient = impact_coefficient
    
    def analyze_trade(
        self,
        decision_price: float,
        execution_price: float,
        size_usd: float,
        market_liquidity: Optional[float] = None,
        decision_time_seconds: float = 0,
        spread_at_execution: Optional[float] = None,
    ) -> TradeExecutionCost:
        """Analyze execution cost for a single trade.
        
        Args:
            decision_price: Price at decision time.
            execution_price: Actual execution price.
            size_usd: Trade size in USD.
            market_liquidity: Available liquidity in USD.
            decision_time_seconds: Time from decision to execution.
            spread_at_execution: Bid-ask spread at execution time.
        
        Returns:
            Trade execution cost breakdown.
        """
        # Fee cost (always paid)
        fee_cost = self.base_fee_pct
        
        # Spread cost
        if spread_at_execution is not None:
            spread_cost = spread_at_execution / 2  # Pay half spread
        else:
            spread_cost = self.base_spread_pct / 2
        
        # Market impact (depends on size and liquidity)
        if market_liquidity and market_liquidity > 0:
            # Square root impact model
            size_ratio = size_usd / market_liquidity
            market_impact_cost = self.impact_coefficient * np.sqrt(size_ratio)
        else:
            market_impact_cost = 0.001  # Minimal impact assumption
        
        # Slippage (difference between decision and execution price)
        slippage_cost = abs(execution_price - decision_price) / decision_price
        
        # Timing cost (additional cost from delay)
        # Assume price moves 0.1% per hour on average
        timing_cost = 0.001 * (decision_time_seconds / 3600)
        
        # Total cost
        total_cost = fee_cost + spread_cost + market_impact_cost + slippage_cost + timing_cost
        
        # Calculate returns (simplified)
        gross_return = 0.0  # Would need entry/exit for real return
        net_return = gross_return - total_cost
        
        return TradeExecutionCost(
            trade_id="",
            gross_return=gross_return,
            net_return=net_return,
            total_cost=float(total_cost),
            spread_cost=float(spread_cost),
            slippage_cost=float(slippage_cost),
            market_impact_cost=float(market_impact_cost),
            fee_cost=float(fee_cost),
            timing_cost=float(timing_cost),
        )
    
    def analyze_backtest_trades(
        self,
        trades: Sequence["TradeRecord"],
        market_liquidity: Optional[dict[str, float]] = None,
    ) -> TCAReport:
        """Analyze transaction costs for backtest trades.
        
        Args:
            trades: List of trade records from backtest.
            market_liquidity: Dict of market_id -> liquidity.
        
        Returns:
            TCA report.
        """
        if not trades:
            return self._empty_report()
        
        market_liquidity = market_liquidity or {}
        
        # Analyze each trade
        trade_costs: list[TradeExecutionCost] = []
        gross_returns: list[float] = []
        net_returns: list[float] = []
        
        cost_breakdown = {
            "spread": 0.0,
            "slippage": 0.0,
            "market_impact": 0.0,
            "fees": 0.0,
            "timing": 0.0,
        }
        
        # Size buckets
        size_buckets = {"small": [], "medium": [], "large": []}
        # Liquidity buckets
        liquidity_buckets = {"low": [], "medium": [], "high": []}
        
        for trade in trades:
            # Get trade attributes
            entry_price = float(getattr(trade, "entry_price", 0.5))
            exit_price = float(getattr(trade, "exit_price", 0.5))
            size = float(getattr(trade, "size_usd", getattr(trade, "size", 100)))
            market_id = getattr(trade, "market_id", "")
            
            liquidity = market_liquidity.get(market_id, 10000)  # Default 10k
            
            # Estimate costs
            spread_cost = self.base_spread_pct / 2
            fee_cost = self.base_fee_pct * 2  # Entry + exit
            
            # Market impact based on size
            if liquidity > 0:
                impact_cost = self.impact_coefficient * np.sqrt(size / liquidity) * 2
            else:
                impact_cost = 0.01
            
            slippage_cost = 0.002  # Estimated slippage
            timing_cost = 0.001  # Estimated timing
            
            total_cost = spread_cost + fee_cost + impact_cost + slippage_cost + timing_cost
            
            # Calculate return
            if entry_price > 0:
                gross_return = (exit_price - entry_price) / entry_price
            else:
                gross_return = 0.0
            net_return = gross_return - total_cost
            
            gross_returns.append(gross_return)
            net_returns.append(net_return)
            
            # Accumulate cost breakdown
            cost_breakdown["spread"] += spread_cost
            cost_breakdown["slippage"] += slippage_cost
            cost_breakdown["market_impact"] += impact_cost
            cost_breakdown["fees"] += fee_cost
            cost_breakdown["timing"] += timing_cost
            
            # Bucket by size
            if size < 500:
                size_buckets["small"].append(total_cost)
            elif size < 2000:
                size_buckets["medium"].append(total_cost)
            else:
                size_buckets["large"].append(total_cost)
            
            # Bucket by liquidity
            if liquidity < 5000:
                liquidity_buckets["low"].append(total_cost)
            elif liquidity < 20000:
                liquidity_buckets["medium"].append(total_cost)
            else:
                liquidity_buckets["high"].append(total_cost)
        
        n_trades = len(trades)
        
        # Average cost breakdown
        cost_breakdown = {k: v / n_trades for k, v in cost_breakdown.items()}
        
        # Average by buckets
        cost_by_size = {
            k: float(np.mean(v)) if v else 0.0 for k, v in size_buckets.items()
        }
        cost_by_liquidity = {
            k: float(np.mean(v)) if v else 0.0 for k, v in liquidity_buckets.items()
        }
        
        # Calculate summary metrics
        total_gross = float(np.sum(gross_returns))
        total_net = float(np.sum(net_returns))
        avg_cost = float(np.mean([g - n for g, n in zip(gross_returns, net_returns)]))
        
        total_cost_pct = (total_gross - total_net) / abs(total_gross) if total_gross != 0 else 0.0
        
        # Breakeven edge
        breakeven_edge = avg_cost
        trades_below_breakeven = sum(1 for g in gross_returns if g < breakeven_edge)
        
        # Implementation shortfall
        impl_shortfall = avg_cost
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            cost_breakdown, cost_by_size, cost_by_liquidity, breakeven_edge
        )
        
        return TCAReport(
            total_trades=n_trades,
            gross_return=total_gross,
            net_return=total_net,
            total_cost=float(total_cost_pct),
            avg_cost_per_trade=avg_cost,
            cost_breakdown=cost_breakdown,
            cost_by_size=cost_by_size,
            cost_by_liquidity=cost_by_liquidity,
            breakeven_edge=float(breakeven_edge),
            trades_below_breakeven=trades_below_breakeven,
            implementation_shortfall=float(impl_shortfall),
            recommendations=recommendations,
        )
    
    def calculate_implementation_shortfall(
        self,
        decision_price: float,
        execution_price: float,
        decision_time: float,
        execution_time: float,
        market_close_price: Optional[float] = None,
        side: str = "buy",
    ) -> ShortfallDecomposition:
        """Decompose implementation shortfall.
        
        Args:
            decision_price: Price at decision time.
            execution_price: Actual execution price.
            decision_time: Timestamp of decision.
            execution_time: Timestamp of execution.
            market_close_price: Final market price (for opportunity cost).
            side: 'buy' or 'sell'.
        
        Returns:
            Shortfall decomposition.
        """
        if side == "buy":
            # For buys, shortfall is positive when execution > decision
            total_shortfall = (execution_price - decision_price) / decision_price
        else:
            # For sells, shortfall is positive when execution < decision
            total_shortfall = (decision_price - execution_price) / decision_price
        
        # Estimate components
        time_elapsed = execution_time - decision_time
        
        # Delay cost: price movement during delay
        # Assume linear price drift
        delay_cost = abs(total_shortfall) * 0.3  # Rough estimate
        
        # Spread cost
        spread_cost = self.base_spread_pct / 2
        
        # Market impact
        market_impact = abs(total_shortfall) * 0.4
        
        # Timing/opportunity cost
        timing_cost = abs(total_shortfall) - delay_cost - spread_cost - market_impact
        timing_cost = max(0, timing_cost)
        
        return ShortfallDecomposition(
            total_shortfall=float(total_shortfall),
            delay_cost=float(delay_cost),
            market_impact=float(market_impact),
            spread_cost=float(spread_cost),
            timing_cost=float(timing_cost),
        )
    
    def calculate_breakeven_edge(
        self,
        avg_cost: float,
        win_rate: float = 0.55,
    ) -> float:
        """Calculate minimum edge required to be profitable.
        
        Args:
            avg_cost: Average cost per trade (as fraction).
            win_rate: Expected win rate.
        
        Returns:
            Minimum edge required.
        """
        # Edge = E[return] - cost
        # For breakeven: Edge = 0
        # E[return] = cost
        # With win_rate p: p * avg_win - (1-p) * avg_loss = cost
        # Assuming avg_win = avg_loss (symmetric):
        # (2p - 1) * avg_move = cost
        # avg_move = cost / (2p - 1)
        
        if win_rate <= 0.5:
            return float("inf")  # Can't break even with <= 50% win rate
        
        breakeven_edge = avg_cost / (2 * win_rate - 1)
        return float(breakeven_edge)
    
    def estimate_optimal_trade_size(
        self,
        target_impact: float,
        market_liquidity: float,
    ) -> float:
        """Estimate optimal trade size for given impact target.
        
        Args:
            target_impact: Target market impact (fraction).
            market_liquidity: Available liquidity in USD.
        
        Returns:
            Optimal trade size in USD.
        """
        # From sqrt impact model: impact = k * sqrt(size / liquidity)
        # size = liquidity * (impact / k)^2
        
        optimal_size = market_liquidity * (target_impact / self.impact_coefficient) ** 2
        return float(optimal_size)
    
    def _generate_recommendations(
        self,
        cost_breakdown: dict[str, float],
        cost_by_size: dict[str, float],
        cost_by_liquidity: dict[str, float],
        breakeven_edge: float,
    ) -> list[str]:
        """Generate cost reduction recommendations."""
        recommendations = []
        
        # Fee recommendations
        if cost_breakdown.get("fees", 0) > 0.03:
            recommendations.append(
                f"Fees ({cost_breakdown['fees']:.1%}) are high. "
                "Consider reducing trade frequency."
            )
        
        # Size recommendations
        if cost_by_size.get("large", 0) > cost_by_size.get("small", 0) * 1.5:
            recommendations.append(
                "Large trades have significantly higher costs. "
                "Consider splitting into smaller orders."
            )
        
        # Liquidity recommendations
        if cost_by_liquidity.get("low", 0) > cost_by_liquidity.get("high", 0) * 2:
            recommendations.append(
                "Low liquidity trades have much higher costs. "
                "Consider minimum liquidity filters."
            )
        
        # Spread recommendations
        if cost_breakdown.get("spread", 0) > 0.01:
            recommendations.append(
                "Spread costs are high. Use limit orders when possible."
            )
        
        # Market impact recommendations
        if cost_breakdown.get("market_impact", 0) > 0.01:
            recommendations.append(
                "Market impact is significant. Reduce order size or "
                "use execution algorithms."
            )
        
        # Breakeven edge
        recommendations.append(
            f"Minimum edge required for profitability: {breakeven_edge:.2%}"
        )
        
        return recommendations
    
    def _empty_report(self) -> TCAReport:
        """Create empty TCA report."""
        return TCAReport(
            total_trades=0,
            gross_return=0.0,
            net_return=0.0,
            total_cost=0.0,
            avg_cost_per_trade=0.0,
            cost_breakdown={},
            cost_by_size={},
            cost_by_liquidity={},
            breakeven_edge=0.0,
            trades_below_breakeven=0,
            implementation_shortfall=0.0,
            recommendations=["No trades to analyze"],
        )
