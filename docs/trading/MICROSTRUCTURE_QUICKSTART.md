# Microstructure Strategies - Quick Start Guide

Get started with Agent 15's microstructure strategies in 3 simple steps.

---

## What Are Microstructure Strategies?

These strategies analyze **orderbook dynamics** to detect trading opportunities:

1. **Imbalance Reversion** - Trades extreme bid/ask imbalances (mean reversion)
2. **Informed Flow Following** - Follows large "smart money" orders (momentum)

**Key Signals:**
- Orderbook imbalances (3:1 bid/ask ratios)
- Large informed orders ($1000+)
- Flow toxicity (VPIN metric)
- Hidden iceberg orders
- Market impact predictions

---

## Step 1: Register Strategies (One-Time Setup)

```bash
cd /Users/florianschabus/polytrader
python scripts/register_agent_15.py
```

**Expected Output:**
```
✅ Registered 2 microstructure strategies

Available strategies:
  - imbalance_reversion
  - informed_flow_following
```

**Verify Registration:**
```bash
python -c "
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
registry = StrategyRegistry()
from polytrader.signals.polymarket.strategies.register_microstructure_strategies import register_microstructure_strategies
register_microstructure_strategies(registry)
print('Registered:', registry.list_all())
"
```

---

## Step 2: Run a Backtest

### Option A: Using CLI (Recommended)

```bash
# Imbalance Reversion Strategy
python scripts/backtest_cli.py run \
  --strategy imbalance_reversion \
  --start 2026-01-17 \
  --end 2026-01-19 \
  --capital 10000 \
  --output results/imbalance_reversion_backtest.json

# Informed Flow Following Strategy
python scripts/backtest_cli.py run \
  --strategy informed_flow_following \
  --start 2026-01-17 \
  --end 2026-01-19 \
  --capital 10000 \
  --output results/informed_flow_following_backtest.json
```

### Option B: Using Python API

```python
from polytrader.signals.polymarket.strategies import (
    ImbalanceReversionStrategy,
    InformedFlowFollowingStrategy,
)
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.data.storage import MarketRepository
from decimal import Decimal

# Setup
db = get_database()
engine = SignalEngine(database=db)

# Create strategies
strategies = [
    ImbalanceReversionStrategy(),
    InformedFlowFollowingStrategy(),
]

# Get markets
with db.session() as session:
    market_repo = MarketRepository(session)
    markets = market_repo.get_active(limit=10)

# Create context
context = StrategyContext(
    account_equity=Decimal("10000"),
    current_positions={},
    available_capital=Decimal("10000"),
)

# Generate signals
results = engine.generate_signals_sync(
    markets=markets,
    strategies=strategies,
    context=context,
)

# Review results
for result in results:
    if result.signals:
        print(f"\n{result.strategy_name}:")
        for signal in result.signals:
            print(f"  {signal.direction.name} {signal.market_id[:8]}...")
            print(f"  Strength: {signal.strength:.2f}")
            print(f"  Metadata: {signal.metadata}")
```

---

## Step 3: Monitor in Production

### Option A: Use Trading Orchestrator (Full System)

The strategies are automatically discovered if registered. Start the trading system:

```bash
python scripts/run_trader.py
```

The orchestrator will:
- ✅ Auto-discover registered strategies
- ✅ Generate signals every 5 minutes (configurable)
- ✅ Monitor strategy health via circuit breakers
- ✅ Track performance metrics

### Option B: Use API Endpoints

```bash
# Start API server
uvicorn polytrader.api.main:app --reload --port 8000

# Test signal generation via API
curl -X POST "http://localhost:8000/api/testing/signal-generation" \
  -H "Content-Type: application/json" \
  -d '{
    "strategy_names": ["imbalance_reversion", "informed_flow_following"],
    "market_ids": [],
    "limit": 10,
    "config": {}
  }'
```

### Option C: Direct Usage (Custom Integration)

```python
from polytrader.signals.polymarket.strategies import ImbalanceReversionStrategy
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
from polytrader.data.storage import get_database

# Initialize components
db = get_database()
analyzer = OrderbookAnalyzer(database=db)
strategy = ImbalanceReversionStrategy(orderbook_analyzer=analyzer)

# Analyze a market
result = strategy.analyze(
    market=market,
    market_data=market_data,
    context=context,
)

# Check for signals
if result.signals:
    signal = result.signals[0]
    print(f"SIGNAL: {signal.direction.name}")
    print(f"Strength: {signal.strength}")
    print(f"Reason: {result.metadata.get('reasoning', [])}")
```

---

## Configuration

### Edit Strategy Parameters

File: `config/microstructure.yaml`

```yaml
# Adjust entry thresholds
imbalance_reversion:
  extreme_imbalance_ratio: 3.0  # Lower = more signals (more risk)
  min_liquidity: 5000.0          # Lower = more markets
  max_toxicity_score: 0.5        # Higher = less filtering

informed_flow_following:
  min_trade_size: 1000.0         # Lower = more signals
  flow_toxicity_threshold: 0.6   # Lower = less selective
```

### Strategy-Specific Settings

**Imbalance Reversion** (Mean Reversion):
- **Best For**: Crypto, Sports markets
- **Entry**: Extreme imbalance (3:1 or worse)
- **Exit**: Normalized imbalance (1.2:1)
- **Hold Time**: 8-12 hours typically
- **Risk**: -10% stop, +15% target

**Informed Flow Following** (Momentum):
- **Best For**: Politics, Current Affairs
- **Entry**: Large aggressive orders (>$1000)
- **Exit**: Flow reversal or volume drop
- **Hold Time**: 12-24 hours typically
- **Risk**: -8% stop, +20% target, trailing stop

---

## Monitoring Performance

### Check Strategy Health

```python
from polytrader.signals.polymarket.strategy_health import StrategyHealthMonitor
from polytrader.data.storage import get_database

db = get_database()
monitor = StrategyHealthMonitor(database=db)

# Load from database
monitor.load_from_database()

# Check health
for strategy_name in ["imbalance_reversion", "informed_flow_following"]:
    metrics = monitor.get_metrics(strategy_name)
    print(f"\n{strategy_name}:")
    print(f"  Status: {metrics.status}")
    print(f"  Total executions: {metrics.total_executions}")
    print(f"  Error rate: {metrics.error_count / max(metrics.total_executions, 1):.1%}")
    print(f"  Avg latency: {metrics.average_latency_ms:.0f}ms")
```

### View Strategy Performance

```python
from polytrader.data.storage import StrategyPerformanceRepository
from polytrader.data.storage import get_database

db = get_database()
with db.session() as session:
    perf_repo = StrategyPerformanceRepository(session)
    
    # Get performance for a strategy
    perf = perf_repo.get("imbalance_reversion")
    if perf:
        print(f"Total signals: {perf.total_signals}")
        print(f"Total trades: {perf.total_trades}")
        print(f"Win rate: {float(perf.win_rate):.1%}")
        print(f"Total PnL: ${float(perf.total_pnl):.2f}")
        print(f"Avg PnL: ${float(perf.average_pnl):.2f}")
```

### Compare Strategies

```python
from polytrader.signals.polymarket.strategy_comparison import StrategyComparisonEngine
from polytrader.data.storage import get_database

db = get_database()
engine = StrategyComparisonEngine(database=db)

# Compare strategies over last 30 days
comparison = await engine.compare_strategies(
    strategy_names=["imbalance_reversion", "informed_flow_following"],
    lookback_days=30,
)

for comp in comparison:
    print(f"\n{comp.strategy_name}:")
    print(f"  Sharpe: {comp.sharpe_ratio:.2f}")
    print(f"  Max DD: {comp.max_drawdown:.1%}")
    print(f"  Win rate: {comp.win_rate:.1%}")
    print(f"  Profit factor: {comp.profit_factor:.2f}")
```

---

## Advanced Usage

### 1. Custom Strategy Parameters

```python
# Create strategy with custom parameters
strategy = ImbalanceReversionStrategy()
strategy.EXTREME_IMBALANCE_RATIO = 2.5  # More aggressive (default: 3.0)
strategy.MIN_LIQUIDITY = 3000.0         # Lower threshold (default: 5000.0)
strategy.MAX_TOXICITY_SCORE = 0.7       # Less strict (default: 0.5)
```

### 2. Use Orderbook Analyzer Directly

```python
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer

analyzer = OrderbookAnalyzer(database=db)

# Detect liquidity events
events = analyzer.detect_liquidity_events(
    market_id="market_123",
    outcome_id="outcome_456",
    lookback_window=5,
)

for event in events:
    print(f"{event.event_type}: {event.magnitude:.2f}x at {event.timestamp}")

# Calculate flow toxicity
toxicity = analyzer.calculate_flow_toxicity(
    market_id="market_123",
    outcome_id="outcome_456",
)

if toxicity:
    print(f"Toxicity: {toxicity.toxicity_score:.2f}")
    print(f"Volume imbalance: {toxicity.volume_imbalance:.2f}")

# Estimate market impact
impact = analyzer.estimate_market_impact(
    market_id="market_123",
    outcome_id="outcome_456",
    size=5000.0,  # $5000 order
    side="buy",
)

if impact:
    print(f"VWAP: {impact.vwap_price:.4f}")
    print(f"Slippage: ${impact.total_slippage:.2f}")
    print(f"Price impact: {impact.price_impact_pct:.2%}")
```

### 3. Regime-Based Strategy Selection

```python
from polytrader.signals.polymarket.strategy_comparison import StrategyComparisonEngine

engine = StrategyComparisonEngine(database=db)

# Detect current market regime
regime = await engine.detect_regime_shift(
    market_id="market_123",
    outcome_id="outcome_456",
    lookback_days=7,
)

print(f"Regime: {regime.regime}")
print(f"Volatility: {regime.volatility:.4f}")
print(f"Trend strength: {regime.trend_strength:.4f}")

# Select strategies based on regime
if regime.regime == "trending":
    # Use momentum strategy
    strategy = InformedFlowFollowingStrategy()
elif regime.regime == "mean_reverting":
    # Use mean reversion strategy
    strategy = ImbalanceReversionStrategy()
```

---

## Troubleshooting

### Issue: "No signals generated"

**Check:**
1. Orderbook streaming enabled? (`orderbook_streaming_enabled=true`)
2. Sufficient liquidity? (Markets need >$5K liquidity)
3. Recent data? (Orderbook <5 minutes old)
4. Markets open? (Need >1 hour to close)

**Debug:**
```python
# Check orderbook data availability
from polytrader.data.storage import OrderbookSnapshotRepository

with db.session() as session:
    ob_repo = OrderbookSnapshotRepository(session)
    snapshots = ob_repo.get_recent(market_id, outcome_id, limit=10)
    print(f"Found {len(snapshots)} orderbook snapshots")
```

### Issue: "Strategy circuit breaker open"

**Cause:** Too many errors (>5 in 60 seconds)

**Solution:**
```python
# Check error logs
monitor = StrategyHealthMonitor(database=db)
metrics = monitor.get_metrics("imbalance_reversion")
print(f"Recent errors: {list(metrics.recent_errors)}")

# Reset circuit breaker (if errors fixed)
monitor.reset_circuit_breaker("imbalance_reversion")
```

### Issue: "Low confidence scores"

**Cause:** Markets don't meet entry criteria

**Solutions:**
1. Lower thresholds in `config/microstructure.yaml`
2. Enable more market categories
3. Check orderbook data quality
4. Verify flow toxicity not too high/low

---

## Best Practices

### 1. Start Conservative
- Use default parameters first
- Test on paper trading before live
- Monitor for 1 week before adjusting

### 2. Category Selection
- **Imbalance Reversion**: Crypto, Sports, NBA (high liquidity)
- **Informed Flow**: Politics, Current Affairs (informed traders)

### 3. Risk Management
- Always use stop losses (default: -10% and -8%)
- Monitor circuit breakers daily
- Review health metrics weekly

### 4. Performance Review
- Compare Sharpe ratios monthly
- Track drawdowns
- Adjust thresholds based on regime

---

## Next Steps

1. **Run your first backtest** - Use Step 2 above
2. **Review configuration** - Edit `config/microstructure.yaml`
3. **Monitor health** - Check circuit breakers and metrics
4. **Optimize parameters** - Adjust based on performance

**Questions?** Check:
- Full docs: `docs/AGENT_15_PRODUCTION_READINESS.md`
- Config file: `config/microstructure.yaml`
- Tests: `tests/test_microstructure_strategies.py`
- Logs: `logs/polytrader.log`
