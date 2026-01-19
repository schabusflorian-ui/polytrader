#!/usr/bin/env python3
"""
Quick example: Using microstructure strategies
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.signals.polymarket.strategies import (
    ImbalanceReversionStrategy,
    InformedFlowFollowingStrategy,
)
from polytrader.data.storage import get_database, MarketRepository
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.signal_engine import SignalEngine
from decimal import Decimal

print("=" * 70)
print("MICROSTRUCTURE STRATEGIES - QUICK EXAMPLE")
print("=" * 70)

# 1. Create strategies
print("\n1. Creating strategies...")
imbalance_strategy = ImbalanceReversionStrategy()
flow_strategy = InformedFlowFollowingStrategy()
print(f"✅ {imbalance_strategy.name} v{imbalance_strategy.version}")
print(f"✅ {flow_strategy.name} v{flow_strategy.version}")

# 2. Setup signal engine
print("\n2. Setting up signal engine...")
db = get_database()
engine = SignalEngine(
    database=db,
    enable_caching=True,
    persist_results=True,
)
print("✅ Signal engine ready")

# 3. Get markets to analyze
print("\n3. Fetching active markets...")
with db.session() as session:
    market_repo = MarketRepository(session)
    markets = market_repo.get_active(limit=5)
print(f"✅ Found {len(markets)} active markets")

if not markets:
    print("⚠️  No active markets found. Add some markets first!")
    sys.exit(0)

# 4. Create trading context
print("\n4. Creating trading context...")
context = StrategyContext(
    account_equity=Decimal("10000"),
    current_positions={},
    available_capital=Decimal("10000"),
)
print("✅ Context ready (Capital: $10,000)")

# 5. Generate signals
print("\n5. Generating signals...")
strategies = [imbalance_strategy, flow_strategy]
results = engine.generate_signals_sync(
    markets=markets,
    strategies=strategies,
    context=context,
)

# 6. Display results
print(f"\n6. Results: {len(results)} strategy results generated")
print("=" * 70)

signals_found = 0
for result in results:
    if result.signals:
        signals_found += len(result.signals)
        print(f"\n📊 {result.strategy_name}")
        print(f"   Confidence: {result.confidence:.2%}")
        print(f"   Execution time: {result.execution_latency_ms:.0f}ms")
        
        for signal in result.signals:
            print(f"\n   🎯 SIGNAL: {signal.direction.name}")
            print(f"      Market: {signal.market_id[:12]}...")
            print(f"      Strength: {signal.strength:.2f}")
            print(f"      Price: ${float(signal.price):.4f}")
            
            # Show reasoning
            if signal.metadata:
                reasoning = signal.metadata.get('reasoning', [])
                if reasoning:
                    print(f"      Reasoning:")
                    for reason in reasoning[:3]:  # Show first 3 reasons
                        print(f"        • {reason}")

if signals_found == 0:
    print("\n⚠️  No signals generated.")
    print("   This is normal if markets don't meet criteria:")
    print("   • Imbalance Reversion needs 3:1+ bid/ask imbalance")
    print("   • Informed Flow needs $1000+ aggressive orders")
    print("   • Both need >$5K liquidity and <5min old data")
else:
    print(f"\n✅ Generated {signals_found} signals!")

print("\n" + "=" * 70)
print("For more details, see: docs/MICROSTRUCTURE_QUICKSTART.md")
print("=" * 70)
