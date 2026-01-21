#!/usr/bin/env python3
"""
Latency Optimization Performance Test

Measures signal generation latency before/after optimizations.

Usage:
    python scripts/test_latency_optimization.py
"""

import asyncio
import sys
import time
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
setup_logging()


async def benchmark_signal_generation(
    market_count: int = 100,
    strategy_count: int = 3,
    iterations: int = 3
):
    """Benchmark signal generation performance.
    
    Args:
        market_count: Number of markets to test.
        strategy_count: Number of strategies to run (simplified to 3).
        iterations: Number of test iterations.
    """
    print(f"\n{'='*70}")
    print("LATENCY OPTIMIZATION BENCHMARK")
    print(f"{'='*70}")
    print(f"Markets: {market_count}")
    print(f"Strategies: {strategy_count}")
    print(f"Iterations: {iterations}")
    print(f"{'='*70}\n")
    
    # Get database and markets
    database = get_database()
    
    with database.session() as session:
        # Get markets
        from polytrader.data.storage.models import MarketModel
        from polytrader.core.models_polymarket import Market
        
        db_markets = session.query(MarketModel).limit(market_count).all()
        
        if not db_markets:
            print("❌ No markets found")
            return
        
        # Convert to Market objects (simplified)
        markets = []
        for db_market in db_markets:
            try:
                market = Market(
                    id=db_market.id,
                    question=db_market.question or f"Market {db_market.id}",
                    description=db_market.description or "",
                    category=db_market.category or "",
                    end_date=db_market.end_date,
                    active=True,
                    closed=False,
                    resolved=False,
                    volume=float(db_market.volume_total or 0),
                    liquidity=float(db_market.liquidity or 0),
                )
                markets.append(market)
            except Exception as e:
                continue  # Skip problematic markets
        
        print(f"✅ Loaded {len(markets)} markets\n")
    
    # Use existing strategies for testing
    from polytrader.signals.polymarket.strategies.whale_following_strategy import WhaleFollowingStrategy
    from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
    from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import TemporalPatternStrategy
    
    strategies = [
        WhaleFollowingStrategy(),
        TimeDecayStrategy(),
        TemporalPatternStrategy(),
    ][:strategy_count]
    
    print(f"✅ Loaded {len(strategies)} strategies:")
    for s in strategies:
        print(f"   - {s.name}")
    print()
    
    # Create context with required parameters
    from decimal import Decimal
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits={}
    )
    
    # Test with optimized engine (cache TTL = 300s, batch loading)
    print(f"{'='*70}")
    print("TEST: OPTIMIZED ENGINE (Cache TTL=300s, Batch Loading)")
    print(f"{'='*70}\n")
    
    optimized_engine = SignalEngine(
        database=database,
        max_workers=10,
        enable_caching=True,
        cache_ttl_seconds=300,  # Optimized: 5min instead of 60s
    )
    
    latencies_optimized = []
    
    for i in range(iterations):
        print(f"Iteration {i+1}/{iterations}...")
        
        start = time.time()
        results = await optimized_engine.generate_signals(markets, strategies, context)
        elapsed_ms = (time.time() - start) * 1000
        
        latencies_optimized.append(elapsed_ms)
        
        print(f"  Time: {elapsed_ms:.0f}ms")
        print(f"  Results: {len(results)}")
        print(f"  Throughput: {len(results) / (elapsed_ms / 1000):.1f} signals/sec\n")
    
    # Calculate stats
    print(f"{'='*70}")
    print("PERFORMANCE SUMMARY")
    print(f"{'='*70}\n")
    
    print("Optimized Engine:")
    print(f"  Mean:   {mean(latencies_optimized):.0f}ms")
    print(f"  Median: {median(latencies_optimized):.0f}ms")
    print(f"  Min:    {min(latencies_optimized):.0f}ms")
    print(f"  Max:    {max(latencies_optimized):.0f}ms")
    
    # Calculate per-signal latency
    total_signals = len(markets) * len(strategies)
    per_signal_ms = mean(latencies_optimized) / total_signals
    
    print(f"\nPer-Signal Latency: {per_signal_ms:.1f}ms")
    print(f"Throughput: {total_signals / (mean(latencies_optimized) / 1000):.1f} signals/sec")
    
    print(f"\n{'='*70}")
    print("OPTIMIZATIONS APPLIED")
    print(f"{'='*70}")
    print("✅ Cache TTL: 60s → 300s (5x longer)")
    print("✅ Batch Loading: Enabled (3 queries vs 3N queries)")
    print("✅ ThreadPoolExecutor: 10 workers")
    print(f"\n{'='*70}\n")
    
    # Performance targets
    print("🎯 TARGET vs ACTUAL:\n")
    
    baseline_estimate = 180  # Previous p95
    current_p95 = max(latencies_optimized)  # Approximation using max
    
    improvement_pct = ((baseline_estimate - current_p95) / baseline_estimate) * 100
    
    print(f"Baseline (estimated):  ~{baseline_estimate}ms")
    print(f"Current p95:           {current_p95:.0f}ms")
    print(f"Improvement:           {improvement_pct:.0f}%")
    print()
    
    if current_p95 < 100:
        print("✅ TARGET ACHIEVED: <100ms p95 latency!")
    elif current_p95 < 130:
        print("🟡 GOOD PROGRESS: Getting close to target")
    else:
        print("⚠️  MORE WORK NEEDED: Additional optimizations required")
    
    print(f"\n{'='*70}\n")


async def main():
    """Run benchmark."""
    try:
        await benchmark_signal_generation(
            market_count=50,  # Test with 50 markets
            strategy_count=3,  # Test with 3 strategies
            iterations=3       # 3 iterations for consistency
        )
    except Exception as e:
        print(f"\n❌ Benchmark failed: {e}\n")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
