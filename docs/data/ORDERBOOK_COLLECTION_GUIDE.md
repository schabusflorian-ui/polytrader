# Orderbook Collection Guide

## Overview

This guide explains how to start collecting orderbook snapshots to build microstructure history for trading strategies.

**Current Status:**
- ✅ OHLCV Bars: 190,154 bars (11K+ markets, 47+ hours)
- ❌ Orderbook Snapshots: 0 (not yet started)

**Goal:** Collect orderbook snapshots to enable:
- Spread analysis over time
- Liquidity event detection
- Hidden order inference
- Flow toxicity measurement  
- Market impact models

---

## Quick Start

### 1. Check Current Status

```bash
python scripts/check_orderbook_collection.py
```

Output:
```
ORDERBOOK COLLECTION STATUS
Total Snapshots: 0
❌ No orderbook snapshots collected yet!
```

### 2. Start Collection (Recommended)

```bash
# Start snapshot collection (5-minute intervals, 100 markets)
python scripts/start_orderbook_collection.py --mode snapshot --interval 300 --limit 100
```

### 3. Monitor Collection

In another terminal:
```bash
# Watch live updates
python scripts/check_orderbook_collection.py --watch

# Or check status periodically
python scripts/check_orderbook_collection.py --detailed
```

### 4. Verify Data

After 1 hour:
```bash
python scripts/check_orderbook_collection.py
```

Expected output:
```
Total Snapshots: ~1,200
Time Range: 1 hour
Markets: 100
Collection Rate: 1,200 snapshots/hour
✅ Active collection
```

---

## Collection Modes

### Mode 1: Snapshot (Recommended)

**Best for:** Getting started, reliability, simplicity

**How it works:** Polls orderbook API at regular intervals

**Usage:**
```bash
python scripts/start_orderbook_collection.py \
  --mode snapshot \
  --interval 300 \
  --limit 100
```

**Pros:**
- Simple and reliable
- Easy to debug
- Predictable resource usage
- Matches OHLCV 5-minute timeframe

**Cons:**
- Lower frequency than streaming
- May miss rapid price changes

**Recommended settings:**
- Interval: 300s (5 minutes) to match OHLCV
- Limit: Start with 50-100 markets
- Scale up once stable

### Mode 2: Streaming

**Best for:** High-frequency data, real-time analysis

**How it works:** WebSocket connection for live updates

**Usage:**
```bash
python scripts/start_orderbook_collection.py \
  --mode streaming \
  --limit 100
```

**Pros:**
- Real-time updates
- Higher frequency data
- Captures rapid changes

**Cons:**
- More complex
- Requires stable WebSocket connection
- Higher resource usage

**When to use:** After snapshot mode is stable and you need sub-minute granularity

### Mode 3: Full Intelligence

**Best for:** Comprehensive data collection

**How it works:** Runs full intelligence orchestrator (orderbook + OHLCV + trades + metrics)

**Usage:**
```bash
python scripts/start_orderbook_collection.py --mode full
```

**Pros:**
- Collects all data types
- Includes analysis and quality checks
- Discovers new markets automatically

**Cons:**
- Most resource-intensive
- Complex to debug
- May be overkill for orderbook-only needs

---

## Configuration

### Config File

See `config/orderbook_collection.yaml` for all settings.

Key settings:
```yaml
collection_mode: snapshot

snapshot:
  interval_seconds: 300  # 5 minutes
  max_markets: 100
  min_liquidity_usd: 1000
  
quality:
  min_spread: 0.0001
  max_spread: 0.99
  reject_empty_orderbooks: true
```

### Environment Variables

Can also configure via `.env`:
```env
ORDERBOOK_STREAMING_ENABLED=true
ORDERBOOK_MAX_SNAPSHOT_HISTORY=1000
```

---

## Collection Timeline & Data Goals

### Hour 1 (Initial Test)
- **Snapshots:** ~1,200 (100 markets × 12 per market)
- **Goal:** Verify collection is working
- **Action:** Monitor every 15 minutes

### Day 1 (Stability)
- **Snapshots:** ~28,800 (100 markets × 288 per market)
- **Goal:** Confirm stability over 24 hours
- **Action:** Check every few hours

### Week 1 (Production)
- **Snapshots:** ~200,000 (100 markets × 2,000 per market)
- **Goal:** Enough data for microstructure strategies
- **Action:** Begin strategy development

### Month 1 (Mature)
- **Snapshots:** ~850,000 (100 markets × 8,500 per market)
- **Goal:** Rich historical data for analysis
- **Action:** Full microstructure analysis

---

## Data Quality Checks

### Automatic Checks

The collection service automatically:
- ✅ Validates bid/ask prices
- ✅ Checks for crossed orderbooks (bid > ask)
- ✅ Filters empty snapshots
- ✅ Verifies spread constraints
- ✅ Logs errors without crashing

### Manual Verification

```bash
# Check data quality
python scripts/check_orderbook_collection.py --detailed
```

Look for:
- ✅ Recent activity (last hour) > 0
- ✅ Missing bids/asks < 5%
- ✅ Crossed books < 1%
- ✅ Collection rate stable

---

## Monitoring & Alerts

### Live Monitoring

```bash
# Watch collection in real-time
python scripts/check_orderbook_collection.py --watch
```

Output:
```
[22:30:15] Total: 1,234 | New: +12 | Rate: 72/min | Latest: 22:30:10
[22:30:25] Total: 1,246 | New: +12 | Rate: 72/min | Latest: 22:30:20
```

### Key Metrics

| Metric | Good | Warning | Critical |
|--------|------|---------|----------|
| Collection rate | >1/min | 0.5-1/min | <0.5/min |
| Failure rate | <5% | 5-10% | >10% |
| Recent activity | <1 hour | 1-2 hours | >2 hours |
| Missing data | <5% | 5-10% | >10% |

### Alerts

Set up alerts for:
- ⚠️ No snapshots for >10 minutes
- ⚠️ Failure rate >10%
- ⚠️ Collection rate dropped >50%
- ⚠️ Disk space <1GB

---

## Troubleshooting

### No Snapshots Collected

**Symptoms:** `Total Snapshots: 0` after 10+ minutes

**Causes:**
1. Service not running
2. API errors
3. Network issues
4. No markets found

**Solutions:**
```bash
# Check if service is running
ps aux | grep orderbook_collection

# Restart with verbose logging
python scripts/start_orderbook_collection.py --mode snapshot --limit 10

# Check API connectivity
curl https://clob.polymarket.com/status
```

### Low Collection Rate

**Symptoms:** <0.5 snapshots/minute

**Causes:**
1. API rate limiting
2. Slow network
3. Too many markets

**Solutions:**
```bash
# Reduce market count
python scripts/start_orderbook_collection.py --mode snapshot --limit 50

# Increase interval
python scripts/start_orderbook_collection.py --mode snapshot --interval 600
```

### High Failure Rate

**Symptoms:** >10% snapshots failing

**Causes:**
1. Invalid market IDs
2. Markets closed
3. API changes

**Solutions:**
```bash
# Check error logs
tail -f logs/orderbook_collection.log

# Restart with fresh market discovery
python scripts/start_orderbook_collection.py --mode snapshot --limit 100
```

### WebSocket Disconnects (Streaming Mode)

**Symptoms:** "Connection lost" messages

**Causes:**
1. Network instability
2. Server restarts
3. Rate limiting

**Solutions:**
```bash
# Service auto-reconnects, but if persistent:
# Switch to snapshot mode (more reliable)
python scripts/start_orderbook_collection.py --mode snapshot
```

---

## Using Collected Data

### In Strategies

```python
from polytrader.signals.polymarket import OrderbookAnalyzer
from polytrader.data.storage import OrderbookSnapshotRepository

# In your strategy's analyze() method
repo = OrderbookSnapshotRepository(session)
recent_snapshots = repo.get_recent(market_id, outcome_id, limit=100)

# Analyze spread evolution
spreads = [s.spread for s in recent_snapshots]
avg_spread = sum(spreads) / len(spreads)

# Detect liquidity events
analyzer = OrderbookAnalyzer()
events = analyzer.detect_liquidity_events(market_id, outcome_id)
```

### In Analysis

```python
# Load orderbook history
with get_database().session() as session:
    result = session.execute(text('''
        SELECT timestamp, bid_price, ask_price, spread
        FROM orderbook_snapshots
        WHERE market_id = :market_id
        ORDER BY timestamp
    '''), {'market_id': market_id})
    
    df = pd.DataFrame(result.fetchall(), columns=['timestamp', 'bid', 'ask', 'spread'])
    
    # Analyze spread patterns
    df['spread_ma'] = df['spread'].rolling(20).mean()
    df['spread_volatility'] = df['spread'].rolling(20).std()
```

### In Backtests

```python
# BacktestEngine automatically loads orderbook data if available
engine = BacktestEngine()
result = engine.run_backtest(
    strategy=ImbalanceReversionStrategy(),
    start_date=datetime(2026, 1, 17),
    end_date=datetime(2026, 1, 19),
)
```

---

## Best Practices

### Starting Out

1. **Start small:** 50-100 markets, 5-minute intervals
2. **Monitor closely:** First hour, check every 15 minutes
3. **Verify stability:** Run for 24 hours before scaling
4. **Test dry-run first:** Use `--dry-run` flag

### Production

1. **Run in background:** Use `screen` or `tmux`
2. **Log rotation:** Set up log rotation for long-term runs
3. **Disk monitoring:** Snapshots grow ~1GB per week per 100 markets
4. **Backup data:** Periodic database backups
5. **Health checks:** Automated monitoring every hour

### Scaling Up

1. Start: 100 markets @ 5 minutes
2. Week 1: 250 markets @ 5 minutes
3. Month 1: 500 markets @ 5 minutes
4. Or: 100 markets @ 1 minute (more granular)

### Data Retention

After 6 months, you'll have massive data. Consider:
- Aggregating old snapshots (1min → 5min → 15min)
- Archiving markets that closed
- Keeping only recent high-frequency data
- TimescaleDB compression policies

---

## Integration with Existing Systems

### With OHLCV Data

Orderbook snapshots complement OHLCV bars:
- **OHLCV:** Price movement over time
- **Orderbook:** Liquidity depth and spread

Both at 5-minute intervals provides complete picture:
```python
# Combined analysis
ohlcv_bars = bar_repo.get_recent(market_id, outcome_id, limit=100)
orderbook_snaps = ob_repo.get_recent(market_id, outcome_id, limit=100)

# Correlate price moves with liquidity changes
for bar, snap in zip(ohlcv_bars, orderbook_snaps):
    if bar.close > bar.open and snap.spread < 0.01:
        # Bullish move with tight spread = strong signal
        pass
```

### With Microstructure Strategies

Agent 15 strategies (Imbalance Reversion, Informed Flow) will automatically use orderbook data:
```python
strategy = ImbalanceReversionStrategy()
result = strategy.analyze(market, market_data, context)
# Uses market_data.orderbook_data if available
```

### With Signal Engine

SignalEngine automatically loads orderbook data:
```python
engine = SignalEngine(strategies=[...])
signals = await engine.generate_signals(markets)
# Orderbook data included in MarketData for each market
```

---

## FAQ

**Q: How long until I have useful data?**  
A: 24 hours gives you enough for basic analysis. 7 days is ideal for strategy development.

**Q: How much disk space does it use?**  
A: ~1GB per week per 100 markets (with 5-minute intervals).

**Q: Can I collect from all 12K+ markets?**  
A: Technically yes, but start smaller. 12K markets @ 5min = 2.4M snapshots/day.

**Q: What if collection stops?**  
A: Just restart. Gaps in data are OK. Collection resumes where it left off.

**Q: Can I change interval while running?**  
A: No, stop and restart with new interval. Data from different intervals is fine.

**Q: Do I need orderbook data to trade?**  
A: No, but it significantly improves microstructure strategies (Agent 15).

**Q: Should I use snapshot or streaming mode?**  
A: Start with snapshot (simpler). Only use streaming if you need sub-minute data.

---

## Next Steps

1. ✅ **Start collection:** `python scripts/start_orderbook_collection.py --mode snapshot`
2. ⏳ **Monitor for 1 hour:** Verify it's working
3. ⏳ **Let run for 24 hours:** Check stability
4. ⏳ **After 7 days:** Begin using data in strategies
5. ⏳ **Scale up:** Increase markets or frequency as needed

**Remember:** The goal is continuous, stable collection. Start simple, verify it works, then scale up.

---

## Support

**Issues?**
1. Check troubleshooting section above
2. Review logs: `logs/orderbook_collection.log`
3. Test with dry-run: `--dry-run` flag
4. Start with minimal config (10 markets, 5min interval)

**See Also:**
- `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` - OHLCV data usage
- `docs/MICROSTRUCTURE_QUICKSTART.md` - Using microstructure strategies
- `examples/microstructure_example.py` - Code examples
- `config/orderbook_collection.yaml` - Full configuration reference

---

**Status:** Ready to start! Run `python scripts/start_orderbook_collection.py --mode snapshot` to begin.
