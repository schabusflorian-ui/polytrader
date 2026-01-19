"""
Backtest IC Analyzer - Analyze IC from backtest results.

Integrates IC analysis into the backtest framework to validate
strategy predictive power on historical data.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.analytics.ic_calculator import (
    ICCalculator,
    ICAnalysis,
    TradeOutcome,
)

if TYPE_CHECKING:
    from polytrader.backtest.engine import BacktestResult

logger = get_logger(__name__)


class BacktestICAnalyzer:
    """
    Analyzes IC for strategies using backtest results.
    
    Integrates with backtest framework to automatically calculate
    IC after each backtest run.
    """
    
    def __init__(self, ic_calculator: ICCalculator = None):
        """Initialize backtest IC analyzer.
        
        Args:
            ic_calculator: IC calculator instance (creates default if None).
        """
        self.ic_calc = ic_calculator or ICCalculator()
    
    def analyze_backtest_results(
        self,
        backtest_results,  # BacktestResult type
    ) -> dict[str, ICAnalysis]:
        """Calculate IC for each strategy from backtest results.
        
        Args:
            backtest_results: Results from backtest run.
        
        Returns:
            Dictionary mapping strategy_name -> ICAnalysis.
        """
        # Group trades by strategy
        trades_by_strategy = defaultdict(list)
        for trade in backtest_results.trades:
            strategy_name = getattr(trade, 'strategy_name', 'unknown')
            trades_by_strategy[strategy_name].append(trade)
        
        ic_by_strategy = {}
        
        # Calculate IC for each strategy
        for strategy_name, trades in trades_by_strategy.items():
            if not trades:
                continue
            
            # Convert trades to signals and outcomes
            signals = []
            outcomes = []
            
            for trade in trades:
                # Create signal from trade
                # Assuming trade has original signal data
                signal_strength = getattr(trade, 'signal_strength', 0.5)
                signal_confidence = getattr(trade, 'signal_confidence', signal_strength)
                
                signal = Signal(
                    market_id=trade.market_id,
                    outcome_id=getattr(trade, 'outcome_id', ''),
                    timestamp=trade.entry_timestamp,
                    direction=trade.direction,
                    strength=signal_strength,
                    confidence=signal_confidence,
                    source=strategy_name,
                )
                signals.append(signal)
                
                # Create outcome from trade
                return_pct = (trade.exit_price - trade.entry_price) / trade.entry_price
                if trade.direction == SignalDirection.SHORT:
                    return_pct = -return_pct
                
                outcome = TradeOutcome(
                    market_id=trade.market_id,
                    signal_timestamp=trade.entry_timestamp,
                    entry_price=trade.entry_price,
                    exit_price=trade.exit_price,
                    return_pct=return_pct,
                    pnl=trade.pnl,
                    exit_timestamp=trade.exit_timestamp,
                    strategy_name=strategy_name,
                    position_size=getattr(trade, 'size', None),
                )
                outcomes.append(outcome)
            
            # Calculate IC (use all backtest data)
            ic_analysis = self.ic_calc.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
                lookback_days=999999,  # Use all data
            )
            
            ic_by_strategy[strategy_name] = ic_analysis
            
            logger.info(
                "backtest_ic_calculated",
                strategy=strategy_name,
                ic=f"{ic_analysis.ic:.4f}",
                status=ic_analysis.status,
                num_trades=len(trades),
            )
        
        return ic_by_strategy
    
    def generate_ic_report(
        self,
        ic_by_strategy: dict[str, ICAnalysis],
    ) -> str:
        """Generate human-readable IC report for backtest.
        
        Args:
            ic_by_strategy: IC analysis by strategy.
        
        Returns:
            Report string.
        """
        if not ic_by_strategy:
            return "No strategies to analyze."
        
        lines = ["=" * 80]
        lines.append("BACKTEST IC ANALYSIS")
        lines.append("=" * 80)
        lines.append("")
        
        # Sort by IC (descending)
        sorted_strategies = sorted(
            ic_by_strategy.items(),
            key=lambda x: x[1].ic,
            reverse=True,
        )
        
        for strategy_name, ic_analysis in sorted_strategies:
            lines.append(f"Strategy: {strategy_name}")
            lines.append(f"  IC:          {ic_analysis.ic:7.4f} ({ic_analysis.status})")
            lines.append(f"  P-value:     {ic_analysis.ic_pvalue:7.4f}")
            lines.append(f"  Win Rate:    {ic_analysis.win_rate:7.1%}")
            lines.append(f"  Sharpe:      {ic_analysis.sharpe_ratio:7.2f}")
            lines.append(f"  Num Trades:  {ic_analysis.num_signals:7d}")
            lines.append(f"  Mean Return: {ic_analysis.mean_return:7.2%}")
            
            # Add interpretation
            if ic_analysis.status == "STRONG":
                lines.append("  ✓ Strong predictive power")
            elif ic_analysis.status == "WEAK":
                lines.append("  ⚠ Weak but present edge")
            elif ic_analysis.status == "NEGATIVE":
                lines.append("  ✗ Negative IC - predicting wrong direction!")
            elif ic_analysis.status == "NOT_SIGNIFICANT":
                lines.append("  ⚠ Not statistically significant")
            elif ic_analysis.status == "INSUFFICIENT_DATA":
                lines.append("  ⚠ Insufficient data for reliable IC")
            
            lines.append("")
        
        # Summary
        lines.append("=" * 80)
        lines.append("SUMMARY")
        lines.append("=" * 80)
        
        strong = sum(1 for ic in ic_by_strategy.values() if ic.status == "STRONG")
        weak = sum(1 for ic in ic_by_strategy.values() if ic.status == "WEAK")
        negative = sum(1 for ic in ic_by_strategy.values() if ic.status == "NEGATIVE")
        
        lines.append(f"  Strong IC:    {strong}")
        lines.append(f"  Weak IC:      {weak}")
        lines.append(f"  Negative IC:  {negative}")
        lines.append(f"  Total:        {len(ic_by_strategy)}")
        lines.append("")
        
        return "\n".join(lines)
    
    def get_recommended_strategies(
        self,
        ic_by_strategy: dict[str, ICAnalysis],
        min_ic: float = 0.05,
    ) -> list[str]:
        """Get list of strategies recommended for live trading.
        
        Args:
            ic_by_strategy: IC analysis by strategy.
            min_ic: Minimum IC threshold.
        
        Returns:
            List of recommended strategy names.
        """
        recommended = []
        
        for strategy_name, ic_analysis in ic_by_strategy.items():
            if ic_analysis.has_edge() and ic_analysis.ic >= min_ic:
                recommended.append(strategy_name)
        
        logger.info(
            "recommended_strategies",
            total_strategies=len(ic_by_strategy),
            recommended=len(recommended),
            strategies=recommended,
        )
        
        return recommended
