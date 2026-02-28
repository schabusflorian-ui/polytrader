"""
Shadow Mode Deployment - Week 1.

Runs HRP in parallel with baseline planner to compare results
without affecting live trading.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.portfolio import HRPTradePlanner
from polytrader.signals.polymarket.trade_planner import TradePlanner

logger = get_logger(__name__)


@dataclass
class ShadowComparison:
    """Comparison between HRP and baseline allocations."""
    
    timestamp: datetime
    
    # Baseline results
    baseline_n_orders: int
    baseline_total_size: Decimal
    baseline_markets: list[str]
    baseline_sizes: dict[str, Decimal]
    
    # HRP results
    hrp_n_orders: int
    hrp_total_size: Decimal
    hrp_markets: list[str]
    hrp_sizes: dict[str, Decimal]
    hrp_category_exposure: dict[str, float]
    hrp_weights: dict[str, float]
    
    # Comparison
    size_difference_pct: float
    overlap_markets: list[str]
    hrp_only_markets: list[str]
    baseline_only_markets: list[str]
    
    # Metrics
    hrp_portfolio_variance: Optional[float] = None
    hrp_max_weight: Optional[float] = None
    hrp_optimization_duration_ms: Optional[float] = None


class ShadowModeRunner:
    """
    Runs HRP in shadow mode alongside baseline planner.
    
    Logs comparisons for analysis without affecting live trading.
    """
    
    def __init__(
        self,
        baseline_planner: TradePlanner,
        hrp_planner: HRPTradePlanner,
        output_file: str = "deployment/shadow_mode_results.jsonl",
    ):
        """Initialize shadow mode runner.
        
        Args:
            baseline_planner: Existing trade planner (baseline).
            hrp_planner: New HRP trade planner.
            output_file: File to write comparison results.
        """
        self.baseline_planner = baseline_planner
        self.hrp_planner = hrp_planner
        self.output_file = output_file
        
        self.comparisons: list[ShadowComparison] = []
    
    async def run_shadow_comparison(
        self,
        account_equity: Decimal,
        max_trades: int = 10,
        min_signal_strength: float = 0.6,
    ) -> ShadowComparison:
        """Run both planners and compare results.
        
        Args:
            account_equity: Account equity for sizing.
            max_trades: Maximum number of trades.
            min_signal_strength: Minimum signal strength.
        
        Returns:
            Comparison results.
        """
        logger.info(
            "shadow_mode_starting",
            account_equity=float(account_equity),
            max_trades=max_trades,
        )
        
        # Run baseline planner (synchronous)
        try:
            baseline_orders = self.baseline_planner.plan_trades(
                account_equity=account_equity,
                max_trades=max_trades,
                min_signal_strength=min_signal_strength,
            )
        except Exception as e:
            logger.error("baseline_planner_failed", error=str(e))
            baseline_orders = []
        
        # Run HRP planner (synchronous)
        hrp_start = datetime.now(timezone.utc)
        try:
            hrp_orders = self.hrp_planner.plan_trades(
                account_equity=account_equity,
                max_trades=max_trades,
                min_signal_strength=min_signal_strength,
            )
            hrp_duration_ms = (datetime.now(timezone.utc) - hrp_start).total_seconds() * 1000
        except Exception as e:
            logger.error("hrp_planner_failed", error=str(e))
            hrp_orders = []
            hrp_duration_ms = 0
        
        # Extract baseline info
        baseline_markets = [o.market_id for o in baseline_orders]
        baseline_sizes = {o.market_id: o.size for o in baseline_orders}
        baseline_total = sum(o.size for o in baseline_orders)
        
        # Extract HRP info
        hrp_markets = [o.market_id for o in hrp_orders]
        hrp_sizes = {o.market_id: o.size for o in hrp_orders}
        hrp_total = sum(o.size for o in hrp_orders)
        
        # Get HRP metrics
        hrp_category_exposure = {}
        hrp_weights = {}
        hrp_variance = None
        hrp_max_weight = None
        
        if hasattr(self.hrp_planner, 'last_allocation') and self.hrp_planner.last_allocation:
            allocation = self.hrp_planner.last_allocation
            hrp_variance = allocation.portfolio_variance
            hrp_weights = {
                pos.market_id: pos.hrp_weight
                for pos in allocation.positions
            }
            hrp_max_weight = max(hrp_weights.values()) if hrp_weights else None
            
            # Calculate category exposure
            category_sizes = {}
            for pos in allocation.positions:
                cat = getattr(pos, 'category', 'unknown')
                category_sizes[cat] = category_sizes.get(cat, 0.0) + float(pos.size)
            
            total = sum(category_sizes.values())
            if total > 0:
                hrp_category_exposure = {
                    cat: size / total
                    for cat, size in category_sizes.items()
                }
        
        # Compare
        overlap = set(baseline_markets) & set(hrp_markets)
        hrp_only = set(hrp_markets) - set(baseline_markets)
        baseline_only = set(baseline_markets) - set(hrp_markets)
        
        size_diff = 0.0
        if baseline_total > 0:
            size_diff = float((hrp_total - baseline_total) / baseline_total)
        
        comparison = ShadowComparison(
            timestamp=datetime.now(timezone.utc),
            baseline_n_orders=len(baseline_orders),
            baseline_total_size=baseline_total,
            baseline_markets=baseline_markets,
            baseline_sizes=baseline_sizes,
            hrp_n_orders=len(hrp_orders),
            hrp_total_size=hrp_total,
            hrp_markets=hrp_markets,
            hrp_sizes=hrp_sizes,
            hrp_category_exposure=hrp_category_exposure,
            hrp_weights=hrp_weights,
            size_difference_pct=size_diff,
            overlap_markets=list(overlap),
            hrp_only_markets=list(hrp_only),
            baseline_only_markets=list(baseline_only),
            hrp_portfolio_variance=hrp_variance,
            hrp_max_weight=hrp_max_weight,
            hrp_optimization_duration_ms=hrp_duration_ms,
        )
        
        # Log comparison
        self._log_comparison(comparison)
        
        # Save to file
        self._save_comparison(comparison)
        
        # Store in memory
        self.comparisons.append(comparison)
        
        return comparison
    
    def _log_comparison(self, comp: ShadowComparison):
        """Log detailed comparison."""
        logger.info(
            "shadow_mode_comparison",
            timestamp=comp.timestamp.isoformat(),
            # Baseline
            baseline_n_orders=comp.baseline_n_orders,
            baseline_total_size=float(comp.baseline_total_size),
            # HRP
            hrp_n_orders=comp.hrp_n_orders,
            hrp_total_size=float(comp.hrp_total_size),
            hrp_variance=comp.hrp_portfolio_variance,
            hrp_max_weight=comp.hrp_max_weight,
            hrp_duration_ms=comp.hrp_optimization_duration_ms,
            # Comparison
            size_difference_pct=comp.size_difference_pct,
            n_overlap=len(comp.overlap_markets),
            n_hrp_only=len(comp.hrp_only_markets),
            n_baseline_only=len(comp.baseline_only_markets),
        )
        
        # Log category exposure
        for cat, exposure in comp.hrp_category_exposure.items():
            logger.info(
                "hrp_category_exposure",
                category=cat,
                exposure=exposure,
            )
        
        # Log size differences for overlap markets
        for market_id in comp.overlap_markets:
            baseline_size = comp.baseline_sizes.get(market_id, Decimal(0))
            hrp_size = comp.hrp_sizes.get(market_id, Decimal(0))
            
            if baseline_size > 0:
                diff_pct = float((hrp_size - baseline_size) / baseline_size)
                logger.info(
                    "market_size_comparison",
                    market_id=market_id,
                    baseline_size=float(baseline_size),
                    hrp_size=float(hrp_size),
                    diff_pct=diff_pct,
                )
    
    def _save_comparison(self, comp: ShadowComparison):
        """Save comparison to JSONL file."""
        import json
        
        # Convert to JSON-serializable dict
        data = {
            'timestamp': comp.timestamp.isoformat(),
            'baseline': {
                'n_orders': comp.baseline_n_orders,
                'total_size': float(comp.baseline_total_size),
                'markets': comp.baseline_markets,
                'sizes': {k: float(v) for k, v in comp.baseline_sizes.items()},
            },
            'hrp': {
                'n_orders': comp.hrp_n_orders,
                'total_size': float(comp.hrp_total_size),
                'markets': comp.hrp_markets,
                'sizes': {k: float(v) for k, v in comp.hrp_sizes.items()},
                'category_exposure': comp.hrp_category_exposure,
                'weights': comp.hrp_weights,
                'variance': comp.hrp_portfolio_variance,
                'max_weight': comp.hrp_max_weight,
                'duration_ms': comp.hrp_optimization_duration_ms,
            },
            'comparison': {
                'size_difference_pct': comp.size_difference_pct,
                'n_overlap': len(comp.overlap_markets),
                'n_hrp_only': len(comp.hrp_only_markets),
                'n_baseline_only': len(comp.baseline_only_markets),
                'overlap_markets': comp.overlap_markets,
                'hrp_only_markets': comp.hrp_only_markets,
                'baseline_only_markets': comp.baseline_only_markets,
            },
        }
        
        # Append to file
        with open(self.output_file, 'a') as f:
            f.write(json.dumps(data) + '\n')
    
    def get_summary_stats(self) -> dict:
        """Get summary statistics across all comparisons.
        
        Returns:
            Dictionary of summary statistics.
        """
        if not self.comparisons:
            return {}
        
        n = len(self.comparisons)
        
        # Size differences
        size_diffs = [c.size_difference_pct for c in self.comparisons]
        avg_size_diff = sum(size_diffs) / n
        
        # Overlaps
        overlaps = [len(c.overlap_markets) for c in self.comparisons]
        avg_overlap = sum(overlaps) / n
        
        # HRP metrics
        variances = [c.hrp_portfolio_variance for c in self.comparisons if c.hrp_portfolio_variance]
        avg_variance = sum(variances) / len(variances) if variances else None
        
        max_weights = [c.hrp_max_weight for c in self.comparisons if c.hrp_max_weight]
        avg_max_weight = sum(max_weights) / len(max_weights) if max_weights else None
        
        durations = [c.hrp_optimization_duration_ms for c in self.comparisons if c.hrp_optimization_duration_ms]
        avg_duration = sum(durations) / len(durations) if durations else None
        
        return {
            'n_comparisons': n,
            'avg_size_difference_pct': avg_size_diff,
            'avg_market_overlap': avg_overlap,
            'avg_portfolio_variance': avg_variance,
            'avg_max_weight': avg_max_weight,
            'avg_optimization_duration_ms': avg_duration,
        }


# Example usage
async def run_shadow_mode_example():
    """Example of running shadow mode."""
    from polytrader.data.storage.database import Database
    from polytrader.portfolio import HRPTradePlanner
    from polytrader.signals.polymarket.trade_planner import TradePlanner
    
    # Initialize planners
    database = Database()
    
    baseline_planner = TradePlanner(database=database)
    hrp_planner = HRPTradePlanner(
        database=database,
        enable_hrp=True,
        config_path="config/portfolio_optimization.yaml",
    )
    
    # Initialize shadow mode runner
    runner = ShadowModeRunner(
        baseline_planner=baseline_planner,
        hrp_planner=hrp_planner,
    )
    
    # Run comparison
    comparison = await runner.run_shadow_comparison(
        account_equity=Decimal("10000"),
        max_trades=10,
        min_signal_strength=0.6,
    )
    
    print(f"\n=== Shadow Mode Comparison ===")
    print(f"Baseline: {comparison.baseline_n_orders} orders, ${comparison.baseline_total_size}")
    print(f"HRP:      {comparison.hrp_n_orders} orders, ${comparison.hrp_total_size}")
    print(f"Difference: {comparison.size_difference_pct:.1%}")
    print(f"Overlap:    {len(comparison.overlap_markets)} markets")
    print(f"HRP Only:   {len(comparison.hrp_only_markets)} markets")
    print(f"\nHRP Category Exposure:")
    for cat, exp in comparison.hrp_category_exposure.items():
        print(f"  {cat}: {exp:.1%}")
    
    # Get summary stats
    stats = runner.get_summary_stats()
    print(f"\n=== Summary Statistics ===")
    for key, value in stats.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    asyncio.run(run_shadow_mode_example())
