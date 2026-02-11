# Paper Trading Validation Guide - Polytrader on Railway

**Goal**: Understand how to see, test, and analyze paper trading performance on Railway

---

## 🎯 Overview: What You're About to Do

You have a fully functional trading system deployed on Railway with **3 ways to monitor performance**:

1. **API Endpoints** - Direct JSON data (programmatic access)
2. **Grafana Dashboards** - Visual metrics (professional monitoring)
3. **Web Dashboard** - Interactive UI (live monitoring)

This guide shows you **exactly how to use each method** to validate that paper trading is working correctly.

---

## 📋 Prerequisites

Your system is already configured with:
- ✅ Paper trading mode enabled (safe, no real money)
- ✅ PostgreSQL database running on Railway
- ✅ API endpoints for performance metrics
- ✅ Prometheus metrics collection
- ✅ Grafana dashboards (if enabled)
- ✅ Web UI with performance pages

**Current Status**: Check at any time with:
```bash
curl https://your-railway-app.up.railway.app/api/health/live
```

---

## Part 1: Understanding the Data Pipeline

### Where Does Trading Data Come From?

```
Trading Loop (runs live on Railway)
    ↓
Strategy generates signals (multiple strategies)
    ↓
Risk engine validates and sizes positions (Kelly criterion)
    ↓
Paper trading engine simulates execution (no real money)
    ↓
Results stored in PostgreSQL
    ↓
API endpoints / Prometheus metrics / Grafana dashboards
    ↓
You see the results here!
```

### Key Tables That Get Populated

**`strategy_results`** - Every time a strategy makes a decision
- Strategy name
- Market ID / Outcome ID
- Signal strength
- Timestamp
- Metadata

**`strategy_performance`** - Aggregated performance metrics
- Total signals generated
- Total trades executed
- Win rate
- Total PnL
- Average PnL per trade

**`strategy_health`** - System health metrics
- Total executions
- Error count / Success count
- Average latency
- Last error time

---

## Part 2: Method 1 - API Endpoints (Real-Time Data)

### 2.1 Test Basic Connectivity

First, verify your app is running:
```bash
# Simple health check
curl https://your-railway-app.up.railway.app/api/health/live

# Should return:
# {"status": "ok"}
```

### 2.2 Get Strategy Performance

This shows aggregated metrics for all strategies:

```bash
curl https://your-railway-app.up.railway.app/api/performance/strategies \
  -H "Content-Type: application/json"
```

**Response Example:**
```json
[
  {
    "strategy_name": "value_based_market_selection",
    "total_signals": 245,
    "total_trades": 189,
    "profitable_trades": 132,
    "total_pnl": 2350.50,
    "win_rate": 0.6984,
    "average_pnl": 12.43,
    "last_signal_time": "2026-02-11T09:30:00Z",
    "last_trade_time": "2026-02-11T09:28:45Z"
  }
]
```

**What to look for:**
- ✅ `win_rate > 0.55` (target for systematic strategies)
- ✅ `total_pnl > 0` (making money in paper trading)
- ✅ `average_pnl > 0` (positive edge per trade)
- ✅ `last_trade_time` is recent (within last hour)

### 2.3 Get Single Strategy Details

```bash
# Get performance for a specific strategy
curl https://your-railway-app.up.railway.app/api/performance/strategies/value_based_market_selection
```

**Interpretation Example:**
```
win_rate: 0.6984  →  69.84% win rate ✅ (exceeds 55% target)
average_pnl: 12.43  →  Average $12.43 per trade ✅ (positive)
total_pnl: 2350.50  →  Total profit of $2,350.50 ✅ (growing)
```

### 2.4 Check Strategy Health

```bash
# Get health status for all strategies
curl https://your-railway-app.up.railway.app/api/performance/health
```

**Response Example:**
```json
[
  {
    "strategy_name": "value_based_market_selection",
    "status": "healthy",
    "message": "Strategy operating normally",
    "last_trade": "2026-02-11T09:28:45Z",
    "signal_frequency": 45,
    "trade_frequency": 32,
    "win_rate": 0.6984,
    "total_executions": 245,
    "error_count": 0,
    "success_count": 245,
    "average_latency_ms": 23.5
  }
]
```

**Health Indicators:**
| Metric | Good | Warning | Critical |
|--------|------|---------|----------|
| status | healthy | degraded | unhealthy |
| error_count | 0 | <5% of total | >5% of total |
| average_latency_ms | <50 | 50-100 | >100 |
| signal_frequency | >30/hour | 10-30/hour | <10/hour |

### 2.5 Get Recent Trade Results

```bash
# Get last 100 trades
curl "https://your-railway-app.up.railway.app/api/performance/results?limit=100"

# Filter by strategy
curl "https://your-railway-app.up.railway.app/api/performance/results?strategy_name=value_based_market_selection&limit=50"

# Get trades since a specific time
curl "https://your-railway-app.up.railway.app/api/performance/results?since=2026-02-11T00:00:00Z"
```

**Each trade result includes:**
- Strategy name
- Market ID and Outcome ID
- Signal strength
- Confidence level
- Execution latency
- Timestamp

### 2.6 Get Raw Prometheus Metrics

For integration with your own monitoring:

```bash
curl https://your-railway-app.up.railway.app/api/metrics/metrics
```

**Available metrics:**
```
# Execution metrics
polytrader_latency_seconds{quantile="0.50"}  23.5 (P50 latency)
polytrader_latency_seconds{quantile="0.95"}  45.2 (P95 latency)
polytrader_latency_seconds{quantile="0.99"}  78.9 (P99 latency)

# Slippage tracking
polytrader_slippage_bps 3.2 (basis points)

# Trade quality
polytrader_execution_quality 0.94

# PnL
polytrader_pnl_total 2350.50

# Win rate
polytrader_win_rate{strategy="value_based_market_selection"} 0.6984
```

---

## Part 3: Method 2 - Grafana Dashboards (Visual Monitoring)

### 3.1 Access Grafana

If Grafana is configured on Railway:

```
URL: https://your-railway-grafana.up.railway.app
Username: admin
Password: admin (change on first login!)
```

### 3.2 Key Dashboards to Monitor

#### Dashboard 1: PnL Dashboard (MOST IMPORTANT)
Shows real-time performance:
```
Portfolio Value:     $45,230.50
Daily PnL:          +$1,250.00 (+2.85%)
Win Rate:           65.4%
Sharpe Ratio:       1.85
Max Drawdown:       -8.3%
Active Positions:   23
```

**What to look for daily:**
- Portfolio value increasing ✅
- Win rate trending >55% ✅
- Max drawdown <20% ✅
- No error spikes ✅

#### Dashboard 2: Trading Metrics
Shows execution quality:
- Order latency (P50, P95, P99)
- Slippage analysis
- Rate limiter status
- API response times

**Healthy ranges:**
- P50 latency: <30ms
- P95 latency: <50ms
- Average slippage: <5 basis points

#### Dashboard 3: System Health
Shows infrastructure:
- Database connection pool
- API circuit breaker states
- WebSocket status
- Error rates by service

**All should be green:**
- DB connections: <80% pool
- Circuit breakers: closed
- Error rate: <1%

#### Dashboard 4: Strategy Performance
Compares strategies:
- Win rate by strategy
- Average PnL by strategy
- Signal frequency by strategy
- Strategy comparison table

**Questions to answer:**
- Which strategy is performing best?
- Are all strategies generating signals?
- Is any strategy underperforming?

### 3.3 Creating Custom Alerts

In Grafana, set up alerts for:

**Alert 1: Win Rate Drops Below Target**
```
Condition: win_rate < 0.50
Duration: 1 hour
Action: Send Slack notification
```

**Alert 2: High Drawdown**
```
Condition: max_drawdown < -0.15
Duration: 30 minutes
Action: Send Slack + email
```

**Alert 3: System Unhealthy**
```
Condition: error_rate > 0.05
Duration: 5 minutes
Action: Page on-call engineer
```

---

## Part 4: Method 3 - Web Dashboard (Interactive Monitoring)

### 4.1 Access the Web UI

```
URL: https://your-railway-app.up.railway.app
```

### 4.2 Performance Monitoring Page

Real-time metrics:
- Current portfolio value
- Today's PnL and win rate
- Sharpe ratio
- Max drawdown
- Active positions
- Strategy breakdown table

**Refresh every 5 minutes to see live updates**

### 4.3 Performance Deep Dive

Detailed trade analysis:
- Trade-by-trade breakdown
- Entry/exit prices
- Slippage per trade
- Market conditions
- Correlation tracking

**Use this to debug losing trades:**
- Why did this trade lose?
- What were market conditions?
- Was there unexpected slippage?

### 4.4 Portfolio Monitor

Current portfolio state:
- Open positions
- Exposure by strategy
- Concentration risk
- Correlation matrix
- Risk limits

**Daily checklist:**
- No position > 5% of portfolio ✅
- Total exposure <100% ✅
- No extreme correlations ✅

---

## Part 5: Testing Paper Trading Locally First

### 5.1 Run a Quick Paper Trading Test Locally

Before relying on Railway, test locally:

```bash
# Start the trading loop in paper mode (no real execution)
python -m polytrader.cli run-paper-trading \
  --duration 1h \
  --strategies value_based_market_selection,clear_win_detection
```

This will:
1. Load market data from test fixtures
2. Run strategies for 1 hour
3. Simulate paper trading
4. Show results

**Expected output:**
```
Running paper trading for 1 hour...
Loaded 2 strategies
Market data: 1,245 markets loaded

Strategy: value_based_market_selection
  Signals: 23
  Trades: 18
  Winners: 12 (66.7%)
  Total PnL: $245.50

Strategy: clear_win_detection
  Signals: 8
  Trades: 6
  Winners: 5 (83.3%)
  Total PnL: $189.25

Total: $434.75 (avg $18.03/trade)
```

### 5.2 Check Local Database

Verify results were recorded:

```bash
# Connect to local PostgreSQL
psql postgresql://user:password@localhost/polytrader

# Check what was recorded
SELECT
  strategy_name,
  COUNT(*) as total_results,
  SUM(CASE WHEN metadata->>'outcome' = 'win' THEN 1 ELSE 0 END) as wins,
  ROUND(SUM(CASE WHEN metadata->>'pnl' IS NOT NULL THEN (metadata->>'pnl')::numeric ELSE 0 END), 2) as total_pnl
FROM strategy_results
WHERE timestamp > now() - interval '1 hour'
GROUP BY strategy_name;
```

**Expected result:**
```
 strategy_name | total_results | wins | total_pnl
---------------|---------------|------|----------
 value_based... |      23       |  12  |  245.50
 clear_win...   |       8       |   5  |  189.25
```

---

## Part 6: Deploying and Monitoring on Railway

### 6.1 Push to Railway

```bash
# Commit your code
git add -A
git commit -m "feat: ready for paper trading validation on Railway"

# Push to Railway
git push railway main

# Check deployment
railway logs
```

### 6.2 Verify Trading is Running

Check that the trading loop started:

```bash
# Check logs for trading loop startup
railway logs --service trading-loop

# Should see:
# [2026-02-11 10:00:00] Starting trading loop...
# [2026-02-11 10:00:05] Loaded 2 strategies
# [2026-02-11 10:00:10] Connected to database
# [2026-02-11 10:00:15] Starting signal generation...
```

### 6.3 Monitor First 24 Hours

**Hour 0-1: Initialization**
- Verify trading loop started
- Check first signals being generated
- Confirm API endpoints responding

```bash
# Check API responding
curl https://your-app.up.railway.app/api/health/live

# Check strategies exist
curl https://your-app.up.railway.app/api/performance/strategies | jq length
# Should show: 2 (or however many strategies you have)
```

**Hour 1-4: Early Data**
- Check that signals are being generated consistently
- Verify at least 10+ trades executed
- Check win rate is in expected range

```bash
# Get current performance
curl https://your-app.up.railway.app/api/performance/strategies | jq '.[] | {name: .strategy_name, trades: .total_trades, wr: .win_rate}'

# Should see reasonable numbers:
# {
#   "name": "value_based_market_selection",
#   "trades": 15,
#   "wr": 0.67
# }
```

**Hour 4-24: Pattern Recognition**
- Check if performance is consistent
- Identify which strategies are working best
- Monitor for any error patterns

```bash
# Check health over time
while true; do
  echo "=== $(date) ==="
  curl -s https://your-app.up.railway.app/api/performance/health | jq '.[] | {name: .strategy_name, status: .status, errors: .error_count}'
  echo ""
  sleep 300  # Check every 5 minutes
done
```

---

## Part 7: Analyzing Results

### 7.1 What Good Performance Looks Like

**After 1 day (24 hours):**
```
Strategy: value_based_market_selection
✅ Total trades: 50+
✅ Win rate: 55-65%
✅ Average PnL: $10-20 per trade
✅ Errors: 0
✅ Latency: <50ms average

Strategy: clear_win_detection
✅ Total trades: 20+
✅ Win rate: 70%+
✅ Average PnL: $20-30 per trade
✅ Errors: 0
✅ Latency: <30ms average
```

**After 1 week:**
```
✅ Total PnL: +$2,000-5,000
✅ Average daily return: 2-5%
✅ Sharpe ratio: 1.0+
✅ Max drawdown: <-15%
✅ Zero data corruption issues
✅ 99.9% uptime
```

### 7.2 What Bad Performance Looks Like

| Issue | Sign | Solution |
|-------|------|----------|
| Strategy broken | 0 trades | Check logs for errors |
| Poor edge | Win rate <50% | Review signal quality |
| Too slow | Latency >100ms | Profile and optimize |
| Memory leak | Growing latency | Restart and monitor |
| Data stale | No recent trades | Check data pipeline |
| High slippage | >10 bps | Reduce position sizes |

### 7.3 Creating Your Daily Report

```python
#!/usr/bin/env python3
"""Daily performance report."""

import requests
from datetime import datetime, timedelta

BASE_URL = "https://your-app.up.railway.app/api"

def daily_report():
    # Get performance
    perf = requests.get(f"{BASE_URL}/performance/strategies").json()

    total_trades = sum(p['total_trades'] for p in perf)
    total_wins = sum(p['profitable_trades'] for p in perf)
    total_pnl = sum(p['total_pnl'] for p in perf)
    avg_win_rate = sum(p['win_rate'] for p in perf) / len(perf)

    # Print report
    print(f"\n=== Daily Report {datetime.now().date()} ===")
    print(f"Total Trades: {total_trades}")
    print(f"Total Wins: {total_wins} ({total_wins/total_trades*100:.1f}%)")
    print(f"Total PnL: ${total_pnl:,.2f}")
    print(f"Avg Win Rate: {avg_win_rate:.1%}")

    print("\nBy Strategy:")
    for strategy in perf:
        print(f"  {strategy['strategy_name']}")
        print(f"    Trades: {strategy['total_trades']}")
        print(f"    Win Rate: {strategy['win_rate']:.1%}")
        print(f"    PnL: ${strategy['total_pnl']:,.2f}")
        print(f"    Avg/Trade: ${strategy['average_pnl']:.2f}")

if __name__ == "__main__":
    daily_report()
```

### 7.4 Creating Your Weekly Analysis

Run this every Sunday:

```python
#!/usr/bin/env python3
"""Weekly analysis."""

import requests
import numpy as np
from datetime import datetime, timedelta

BASE_URL = "https://your-app.up.railway.app/api"

def weekly_analysis():
    # Get all recent results
    week_ago = (datetime.now() - timedelta(days=7)).isoformat()
    results = requests.get(
        f"{BASE_URL}/performance/results?since={week_ago}&limit=1000"
    ).json()

    # Extract PnL by day
    daily_pnl = {}
    for result in results:
        date = result['timestamp'].split('T')[0]
        pnl = float(result.get('metadata', {}).get('pnl', 0))
        daily_pnl[date] = daily_pnl.get(date, 0) + pnl

    # Calculate statistics
    pnls = list(daily_pnl.values())
    mean = np.mean(pnls)
    std = np.std(pnls)
    sharpe = (mean / std * np.sqrt(252)) if std > 0 else 0

    print(f"\n=== Weekly Analysis ===")
    print(f"Total PnL: ${sum(pnls):,.2f}")
    print(f"Daily Average: ${mean:,.2f}")
    print(f"Daily Std Dev: ${std:,.2f}")
    print(f"Sharpe Ratio (annualized): {sharpe:.2f}")
    print(f"\nDaily Breakdown:")
    for date in sorted(daily_pnl.keys()):
        pnl = daily_pnl[date]
        print(f"  {date}: ${pnl:+,.2f}")

if __name__ == "__main__":
    weekly_analysis()
```

---

## Part 8: Troubleshooting

### No trades being executed

**Check 1: Are signals being generated?**
```bash
curl https://your-app.up.railway.app/api/performance/strategies | jq '.[] | .total_signals'
```
If 0: Check logs for strategy errors

**Check 2: Is data available?**
```bash
# Check if market data is loaded
curl https://your-app.up.railway.app/api/health/live | jq '.market_data'
```

**Check 3: Are there errors?**
```bash
# Check health endpoint
curl https://your-app.up.railway.app/api/performance/health | jq '.[] | select(.error_count > 0)'
```

### Trading loop crashed

```bash
# Check recent logs
railway logs --service trading-loop --tail 100

# Look for:
# - Exception stacktraces
# - OOM (out of memory) errors
# - Database connection failures
# - Unhandled signal errors
```

### Performance degrading over time

**Check for memory leak:**
```bash
# Monitor Railway dashboard for memory usage
# If growing over time: restart the service
railway redeploy
```

**Check for database bloat:**
```bash
# Query growth
psql postgresql://user:password@localhost/polytrader

SELECT
  schemaname,
  tablename,
  pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) as size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
```

### API endpoints timing out

```bash
# Check API logs
railway logs --service api

# Look for slow database queries
# Check database connection pool: should be <80% used

# If timeout persists: scale up resources in Railway dashboard
```

---

## Part 9: The Full Flow - Start to Finish

### Week 1: Setup & Validation

**Day 1-2: Deploy to Railway**
```bash
git push railway main
railway logs  # Watch deployment
```

**Day 2-3: Verify connectivity**
```bash
# Test each method
curl https://your-app.up.railway.app/api/health/live
curl https://your-app.up.railway.app/api/performance/strategies
curl https://your-app.up.railway.app/api/performance/health
```

**Day 3-7: Monitor initial performance**
- Check dashboard daily
- Look for stable signal generation
- Verify trades are executing
- Confirm positive PnL trend

### Week 2-4: Analyze and Optimize

**Analyze results:**
- Which strategies work best?
- Any systematic failures?
- Is latency acceptable?
- Is slippage within bounds?

**Optimize if needed:**
- Adjust position sizes
- Tune Kelly parameters
- Modify risk limits
- Improve signal quality

### Week 4+: Ready for Live Trading

When confident in paper trading results:
- Set realistic performance targets
- Configure live trading credentials
- Start with small position sizes
- Monitor closely for 1-2 weeks

---

## Part 10: Quick Reference

### Daily Monitoring Checklist

```
☐ Check PnL is positive
☐ Verify win rate >55%
☐ Confirm recent trades (within 1h)
☐ Check error count = 0
☐ Verify latency <50ms P95
☐ Confirm all strategies healthy
☐ No slippage spikes >10 bps
☐ Database not bloated
```

### Performance Targets (Paper Trading)

| Metric | Daily | Weekly | Monthly |
|--------|-------|--------|---------|
| Win Rate | 55%+ | 55%+ | 55%+ |
| Return | 0.2-0.5% | 2-5% | 10-20% |
| Sharpe | 0.5+ | 1.0+ | 1.5+ |
| Max DD | <5% | <15% | <20% |
| Slippage | <5 bps | <5 bps | <5 bps |

### Critical API Endpoints

```bash
# Health
curl https://your-app.up.railway.app/api/health/live

# Performance overview
curl https://your-app.up.railway.app/api/performance/strategies

# Single strategy
curl https://your-app.up.railway.app/api/performance/strategies/{name}

# Health check
curl https://your-app.up.railway.app/api/performance/health

# Recent trades
curl https://your-app.up.railway.app/api/performance/results?limit=100

# Prometheus metrics
curl https://your-app.up.railway.app/api/metrics/metrics
```

### Grafana Dashboard URLs (if configured)

- **PnL Dashboard**: `/d/pnl-dashboard`
- **Trading Metrics**: `/d/trading-metrics`
- **System Health**: `/d/system-health`
- **Strategy Performance**: `/d/strategy-performance`

---

## Next Steps

1. **Deploy to Railway** → Push code and verify trading loop starts
2. **Monitor for 24 hours** → Verify signals, trades, and PnL
3. **Analyze first week** → Understand strategy performance
4. **Optimize if needed** → Adjust parameters based on results
5. **Plan live trading** → When confident, transition (if desired)

---

**Last Updated**: February 11, 2026
**System Status**: Paper Trading Mode Active ✅
**Ready to Monitor**: Yes ✅
