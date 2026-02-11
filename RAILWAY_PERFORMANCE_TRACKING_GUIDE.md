# Polytrader Performance Tracking on Railway

**Complete Guide to Monitoring Trading Performance, Metrics, and Strategy Results**

---

## 🚀 Quick Start

Your system has **3 ways to track trading performance**:
1. **Real-time API Endpoints** - JSON data endpoints for programmatic access
2. **Grafana Dashboards** - Professional metrics visualization
3. **Web Dashboard** - React UI for interactive monitoring

All endpoints are available at your Railway deployment URL.

---

## 📊 Method 1: API Endpoints

### Base URL
```
https://your-railway-app.up.railway.app/api
```

### 1.1 Strategy Performance Metrics

Get performance metrics for all strategies:
```bash
curl https://your-railway-app.up.railway.app/api/performance/strategies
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
  },
  {
    "strategy_name": "clear_win_detection",
    "total_signals": 89,
    "total_trades": 67,
    "profitable_trades": 59,
    "total_pnl": 1850.25,
    "win_rate": 0.8806,
    "average_pnl": 27.61,
    "last_signal_time": "2026-02-11T09:32:15Z",
    "last_trade_time": "2026-02-11T09:31:52Z"
  }
]
```

### 1.2 Single Strategy Performance

Get performance for a specific strategy:
```bash
curl https://your-railway-app.up.railway.app/api/performance/strategies/value_based_market_selection
```

**Metrics Returned:**
- `total_signals` - Number of signals generated
- `total_trades` - Number of trades executed
- `profitable_trades` - Winning trades
- `total_pnl` - Total profit/loss in dollars
- `win_rate` - Win rate percentage (0-1)
- `average_pnl` - Average profit per trade

### 1.3 Strategy Health Check

Monitor strategy health and status:
```bash
curl https://your-railway-app.up.railway.app/api/performance/health
```

**Response:**
```json
[
  {
    "strategy_name": "value_based_market_selection",
    "status": "healthy",
    "message": "Strategy operating normally",
    "last_trade": "2026-02-11T09:28:45Z",
    "signal_frequency": 45,
    "trade_frequency": 32,
    "win_rate": 0.6984
  }
]
```

### 1.4 Trade Results

Get detailed trade results:
```bash
curl https://your-railway-app.up.railway.app/api/performance/results
```

**Trade Result Fields:**
- Trade ID
- Strategy name
- Entry price / Exit price
- Quantity
- PnL
- Win/Loss status
- Entry/Exit time
- Market information

### 1.5 Prometheus Metrics

Raw metrics in Prometheus format (for Grafana):
```bash
curl https://your-railway-app.up.railway.app/api/metrics/metrics
```

**Available Metrics:**
- `polytrader_latency_seconds` - Operation latency (P50, P95, P99)
- `polytrader_slippage_bps` - Slippage in basis points
- `polytrader_slippage_trades_total` - Total trades tracked
- `polytrader_execution_quality` - Execution quality score
- `polytrader_pnl_total` - Cumulative PnL
- `polytrader_win_rate` - Strategy win rates

---

## 📈 Method 2: Grafana Dashboards

### 2.1 Setting Up Grafana on Railway

If Grafana is configured in your Railway deployment:

**Access Grafana:**
```
https://your-railway-grafana.up.railway.app
Default: admin / admin (change on first login!)
```

### 2.2 Available Dashboards

Your system includes **8 pre-configured dashboards**:

#### A. Trading Performance Dashboard
**File:** `grafana/dashboards/trading-performance.json`

Shows:
- Portfolio value over time
- Cumulative PnL
- Drawdown analysis
- Win rate trends
- Trade frequency

#### B. PnL Dashboard (Most Important)
**File:** `grafana/dashboards/pnl-dashboard.json`

Shows:
- Real-time account equity
- Daily PnL breakdown
- PnL by strategy
- Equity curve with annotations
- Risk metrics (max drawdown, Sharpe ratio)

#### C. Trading Metrics Dashboard
**File:** `grafana/dashboards/trading-metrics.json`

Shows:
- Order execution metrics
- Latency histograms
- Slippage analysis
- Rate limiter status
- API response times

#### D. System Health Dashboard
**File:** `grafana/dashboards/system-health.json`

Shows:
- Database health and connection pool
- API circuit breaker states
- WebSocket status
- Service uptime
- Error rates

#### E. Strategy Performance Dashboard
**File:** `grafana/dashboards/strategy-performance.json`

Shows:
- Win rate by strategy
- Average PnL per trade
- Trade frequency
- Signal quality metrics
- Strategy comparison

#### F. Trading Overview Dashboard
**File:** `grafana/dashboards/trading-overview.json`

Shows:
- Live order book status
- Open positions
- Recent trades
- Market conditions
- Risk exposure

#### G. Latency Analysis Dashboard
**File:** `grafana/dashboards/latency-analysis.json`

Shows:
- Order validation latency (P50, P95, P99)
- Signal processing time
- API call latency
- Database query performance

#### H. Slippage Monitoring Dashboard
**File:** `grafana/dashboards/slippage-monitoring.json`

Shows:
- Slippage by trade
- Slippage percentiles
- Market impact analysis
- Execution quality

### 2.3 Key Metrics to Monitor

**Daily Checklist:**
1. ✅ **PnL Dashboard**: Is equity growing? Check drawdown levels
2. ✅ **Win Rate**: Target >55% for edge-based strategies
3. ✅ **Slippage**: Keep <5 basis points on average
4. ✅ **Latency**: Order validation should be <50ms P95
5. ✅ **System Health**: All services showing green

---

## 🖥️ Method 3: Web Dashboard

### 3.1 Dashboard Pages Available

Access at: `https://your-railway-app.up.railway.app`

#### Performance Monitoring
**File:** `frontend/src/pages/PerformanceMonitoring.tsx`

Features:
- Real-time PnL display
- Win rate tracking
- Strategy performance comparison
- Rolling metrics (1h, 4h, 24h windows)
- Equity curve visualization
- Sharpe ratio monitoring

#### Performance Deep Dive
**File:** `frontend/src/pages/PerformanceDeepDive.tsx`

Features:
- Detailed trade-by-trade analysis
- Entry/exit analysis
- Slippage breakdown
- Market regime analysis
- Correlation tracking

#### Performance Attribution
**File:** `frontend/src/pages/PerformanceAttribution.tsx`

Features:
- PnL attribution by strategy
- Contribution analysis
- Factor performance
- Risk-adjusted returns

#### Portfolio Monitor
**File:** `frontend/src/pages/PortfolioMonitor.tsx`

Features:
- Open positions
- Exposure analysis
- Concentration risk
- Correlation matrix
- Risk limits monitoring

#### Bet Performance Tracker
**File:** `frontend/src/pages/BetPerformanceTracker.tsx`

Features:
- Historical bet data
- Win/loss analysis
- Calibration tracking
- Probability vs outcome
- Edge analysis

#### Market Intelligence
**File:** `frontend/src/pages/MarketIntelligence.tsx`

Features:
- Market data quality
- Orderbook depth
- Spread analysis
- Volume tracking
- Market regime detection

### 3.2 Dashboard Features

**Live Metrics Display:**
```
Portfolio Value:     $45,230.50
Daily PnL:          +$1,250.00 (+2.85%)
Win Rate:           65.4%
Sharpe Ratio:       1.85
Max Drawdown:       -8.3%
Active Positions:   23
```

**Strategy Breakdown Table:**
```
| Strategy                    | Trades | Win Rate | PnL      | Avg PnL |
|----------------------------|--------|----------|----------|---------|
| value_based_market_selection| 189    | 69.8%    | $2,350.50| $12.43  |
| clear_win_detection        | 67     | 88.1%    | $1,850.25| $27.61  |
| ...                        | ...    | ...      | ...      | ...     |
```

---

## 📊 Recommended Monitoring Strategy

### Real-Time Monitoring (Every hour)
1. Check **PnL Dashboard** in Grafana for equity curve
2. Review **latest trades** via API endpoint
3. Verify **system health** (no red alerts)

### Daily Review (End of day)
1. Calculate **daily PnL** and **win rate**
2. Check **strategy performance** by strategy
3. Review **slippage metrics**
4. Verify **risk limits** not breached

### Weekly Analysis
1. Analyze **rolling Sharpe ratio** (1w window)
2. Compare **strategy relative performance**
3. Check **drawdown** against risk limits
4. Review **market regime** impact

### Monthly Analysis
1. Full **attribution analysis** by strategy
2. **Correlation** between strategies
3. **Edge degradation** analysis
4. **Capital allocation** optimization

---

## 🔍 Specific Metrics to Watch

### 1. Win Rate
- **Definition**: (Profitable Trades) / (Total Trades)
- **Healthy Range**: >55% for systematic strategies
- **Action**: If <50%, review signal quality

### 2. Sharpe Ratio
- **Definition**: Excess return per unit of risk
- **Healthy Range**: >1.0 (better >2.0)
- **Calculation**: (Daily Returns Mean) / (Daily Returns Std Dev)

### 3. Maximum Drawdown
- **Definition**: Peak-to-trough decline
- **Risk Limit**: Default -20%
- **Action**: If >-20%, system enters COOLDOWN mode

### 4. Average Trade PnL
- **Calculation**: Total PnL / Total Trades
- **Healthy Range**: >0 (indicates positive edge)
- **Trend**: Should be stable or increasing

### 5. Slippage
- **Definition**: Difference between intended and actual execution price
- **Healthy Range**: <5 basis points
- **Affected By**: Market conditions, order size, liquidity

### 6. Order Execution Latency
- **P95 Latency Target**: <50ms
- **P99 Latency Target**: <100ms
- **Monitored Operations**: Order validation, signal processing

---

## 🚨 Alert Configuration

### Set Up Alerts in Grafana

#### Alert 1: High Drawdown
```
Condition: Max Drawdown > -15%
Action: Send Slack notification
```

#### Alert 2: Low Win Rate
```
Condition: Win Rate (rolling 24h) < 50%
Action: Send email alert, pause strategy
```

#### Alert 3: High Slippage
```
Condition: Average Slippage > 10 bps
Action: Send alert, reduce position size
```

#### Alert 4: System Unhealthy
```
Condition: Any service status = RED
Action: Page on-call engineer
```

---

## 📈 Sample Query Examples

### Get Last 100 Trades
```bash
curl "https://your-app.up.railway.app/api/performance/results?limit=100"
```

### Filter Results by Strategy
```bash
curl "https://your-app.up.railway.app/api/performance/strategies/value_based_market_selection"
```

### Health Check Specific Strategy
```bash
curl "https://your-app.up.railway.app/api/performance/health/clear_win_detection"
```

### Prometheus Metrics (for custom dashboards)
```bash
curl "https://your-app.up.railway.app/api/metrics/metrics" | grep polytrader_pnl
```

---

## 🐍 Python Script Example: Automated Monitoring

```python
#!/usr/bin/env python3
"""Monitor trading performance and send alerts."""

import requests
import json
from datetime import datetime

BASE_URL = "https://your-railway-app.up.railway.app/api"

def get_performance():
    """Get current performance metrics."""
    response = requests.get(f"{BASE_URL}/performance/strategies")
    return response.json()

def send_alert(message):
    """Send alert (Slack, email, etc)."""
    print(f"[ALERT] {message}")

# Main monitoring loop
perf = get_performance()
total_pnl = sum(s['total_pnl'] for s in perf)
avg_win_rate = sum(s['win_rate'] for s in perf) / len(perf)

print(f"Total PnL: ${total_pnl:,.2f}")
print(f"Avg Win Rate: {avg_win_rate:.1%}")

# Alert if win rate drops
if avg_win_rate < 0.50:
    send_alert("Win rate below 50%!")

# Alert if losing money
if total_pnl < 0:
    send_alert("Daily PnL negative!")
```

---

## 🔧 Integration with External Tools

### Slack Integration
Add alerts to Slack webhook:
```python
import requests
import os

webhook_url = os.getenv("SLACK_WEBHOOK_URL")
message = {"text": f"Daily PnL: ${total_pnl:,.2f}"}
requests.post(webhook_url, json=message)
```

### Email Integration
Send daily performance email:
```python
import smtplib
from email.mime.text import MIMEText

subject = f"Daily Trading Report - {datetime.now().date()}"
body = f"""
Portfolio Value: ${equity:,.2f}
Daily PnL: ${pnl:,.2f}
Win Rate: {win_rate:.1%}
Max Drawdown: {max_dd:.1%}
"""

# Send via SMTP...
```

### Custom Dashboard
Create your own dashboard using the API:
```javascript
// Fetch and display performance data
fetch('https://your-app.up.railway.app/api/performance/strategies')
  .then(r => r.json())
  .then(data => {
    // Render custom UI with data
  });
```

---

## 🎯 Performance Targets (Paper Trading)

Set realistic targets while in paper trading mode:

| Metric | Weekly | Monthly |
|--------|--------|---------|
| Win Rate | 55%+ | 55%+ |
| Return on Capital | 2-5% | 10-20% |
| Sharpe Ratio | 1.0+ | 1.5+ |
| Max Drawdown | <-15% | <-20% |
| Slippage (avg) | <5 bps | <5 bps |

---

## ⚠️ Paper Trading Mode

**Current Status:** ✅ **PAPER TRADING ENABLED**

This means:
- All trades are **simulated** (no real money)
- Perfect for testing and validation
- Transition to live trading when ready (change `paper_trading=False`)

---

## 📞 Troubleshooting

### API Endpoints Not Responding
```bash
# Check health endpoint
curl https://your-app.up.railway.app/api/health/

# Check database connection
# Review Railway logs for errors
```

### Grafana Not Loading Dashboards
1. Verify Prometheus data source is connected
2. Check metrics are being collected: `/api/metrics/metrics`
3. Reload dashboard in Grafana UI

### Missing Performance Data
1. Verify trades are being executed (check trading loop logs)
2. Confirm database tables exist (backtest data loaded?)
3. Check strategy results table is populated

---

## 📚 Further Resources

- **Test Report**: See `TESTING_COMPLETION_REPORT.md`
- **API Documentation**: Available in Swagger UI at `/docs`
- **Grafana Official Docs**: https://grafana.com/docs/
- **Prometheus Metrics**: https://prometheus.io/docs/

---

## 🎉 Next Steps

1. ✅ Verify API endpoints are responding
2. ✅ Set up Grafana dashboards
3. ✅ Configure alerts for your risk tolerances
4. ✅ Monitor daily performance for 1-2 weeks in paper trading
5. ✅ When confident, transition to live trading

**Happy monitoring!** 📊

---

**Last Updated**: February 11, 2026
**System Status**: Paper Trading Mode Active ✅
