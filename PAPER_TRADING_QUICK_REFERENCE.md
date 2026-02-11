# Paper Trading Quick Reference Card

## 🚀 Three Ways to Monitor Paper Trading

### 1️⃣ API Endpoints (JSON data)
```bash
# Get performance for all strategies
curl https://your-app.up.railway.app/api/performance/strategies

# Get performance for one strategy
curl https://your-app.up.railway.app/api/performance/strategies/{name}

# Get health status
curl https://your-app.up.railway.app/api/performance/health

# Get recent trades (last 100)
curl https://your-app.up.railway.app/api/performance/results?limit=100

# Get raw metrics (Prometheus)
curl https://your-app.up.railway.app/api/metrics/metrics
```

**Use When**: You want programmatic access or to build custom dashboards

---

### 2️⃣ Grafana Dashboards (Visual monitoring)
```
URL: https://your-railway-grafana.up.railway.app
Username: admin
Password: admin (change on first login!)
```

**Dashboards:**
- **PnL Dashboard** - Real-time performance (MOST IMPORTANT)
- **Trading Metrics** - Execution quality and latency
- **System Health** - Infrastructure status
- **Strategy Performance** - Compare strategies

**Use When**: You want visual monitoring and professional dashboards

---

### 3️⃣ Web Dashboard (Interactive UI)
```
URL: https://your-app.up.railway.app
```

**Pages:**
- Performance Monitoring - Real-time metrics
- Performance Deep Dive - Trade-by-trade analysis
- Portfolio Monitor - Current positions
- Market Intelligence - Data quality

**Use When**: You want to explore performance interactively

---

## 📊 Key Metrics to Watch

| Metric | Good | Warning | Bad |
|--------|------|---------|-----|
| **Win Rate** | >55% | 50-55% | <50% |
| **Avg PnL/Trade** | >0 | 0-10 | <0 |
| **Sharpe Ratio** | >1.0 | 0.5-1.0 | <0.5 |
| **Max Drawdown** | <-10% | -10 to -20% | >-20% |
| **Latency P95** | <50ms | 50-100ms | >100ms |
| **Error Rate** | 0% | <1% | >1% |
| **Last Trade** | <1h | 1-6h | >6h |

---

## ✅ Daily Monitoring Checklist

**Morning (5 min)**
- [ ] Check PnL is growing: `curl .../performance/strategies | jq '.[].total_pnl'`
- [ ] Win rate is healthy: `curl .../performance/strategies | jq '.[].win_rate'`
- [ ] No errors: `curl .../performance/health | jq '.[].error_count'`

**Afternoon (5 min)**
- [ ] Recent trades exist: `curl .../performance/results?limit=5`
- [ ] Latency normal: `curl .../performance/health | jq '.[].average_latency_ms'`
- [ ] All strategies active: `curl .../performance/strategies | jq 'length'`

**Evening (5 min)**
- [ ] Check Grafana PnL dashboard
- [ ] Review daily total PnL
- [ ] Any alerts triggered?

---

## 🔍 Interpreting Results

### API Response Example

```json
{
  "strategy_name": "value_based_market_selection",
  "total_signals": 245,        // Signals generated
  "total_trades": 189,         // Executed trades
  "profitable_trades": 132,    // Winning trades
  "total_pnl": 2350.50,        // Total profit
  "win_rate": 0.6984,          // 69.84% ✅
  "average_pnl": 12.43,        // Profit per trade ✅
  "last_signal_time": "2026-02-11T09:30:00Z",
  "last_trade_time": "2026-02-11T09:28:45Z"   // Recent ✅
}
```

**Interpretation:**
- ✅ Win rate 69.84% > 55% target
- ✅ Average profit $12.43 > 0
- ✅ Total profit $2,350.50 > 0
- ✅ Last trade <1 hour ago

---

## 🐍 Quick Python Script

```python
import requests

BASE = "https://your-app.up.railway.app/api"

# Get current performance
perf = requests.get(f"{BASE}/performance/strategies").json()

for strategy in perf:
    print(f"{strategy['strategy_name']}")
    print(f"  Trades: {strategy['total_trades']}")
    print(f"  Win Rate: {strategy['win_rate']:.1%}")
    print(f"  PnL: ${strategy['total_pnl']:,.2f}")
```

---

## 🚨 Alert Thresholds

Set up alerts in Grafana for:

| Alert | Condition | Action |
|-------|-----------|--------|
| Win Rate Low | < 50% for 1h | Notify Slack |
| High Drawdown | < -15% | Notify + Slack |
| No Trades | Last trade > 6h ago | Notify + Email |
| Errors | Error rate > 1% | Notify Slack |
| Latency | P95 > 100ms | Monitor |

---

## 🐛 Troubleshooting

**No trades executing?**
```bash
# Check if signals are being generated
curl https://your-app.up.railway.app/api/performance/strategies | jq '.[].total_signals'
# Should be > 0

# Check errors
curl https://your-app.up.railway.app/api/performance/health | jq '.[].error_count'
# Should be 0
```

**Win rate too low?**
- Review signal quality in deep dive page
- Check market conditions during signal generation
- Analyze which markets/outcomes are problematic

**Latency too high?**
- Check database performance
- Monitor Railway resource usage
- Profile slow operations in logs

**Trading loop crashed?**
```bash
# Check logs
railway logs --service trading-loop --tail 100

# Restart if needed
railway redeploy
```

---

## 📈 Performance Targets

**Paper Trading (Safe, simulated)**
- Win Rate: 55%+
- Weekly Return: 2-5%
- Sharpe Ratio: 1.0+
- Max Drawdown: <20%

---

## 🔗 Useful URLs

| Endpoint | Purpose |
|----------|---------|
| `/api/health/live` | Simple health check |
| `/api/performance/strategies` | All strategy performance |
| `/api/performance/health` | Strategy health status |
| `/api/performance/results` | Recent trade results |
| `/api/metrics/metrics` | Prometheus format metrics |
| `/docs` | Swagger UI (API docs) |

---

## 📞 Support

**API not responding?**
```bash
curl https://your-app.up.railway.app/api/health/live
railway logs
```

**Database issues?**
```bash
psql postgresql://user:pass@localhost/polytrader
SELECT COUNT(*) FROM strategy_results;
```

**Need metrics history?**
- Query Prometheus directly
- Check Grafana for time-series data
- Export CSV from dashboard

---

## 🎯 Workflow Examples

### "Quick health check" (30 seconds)
```bash
curl https://your-app.up.railway.app/api/performance/strategies | \
  jq '.[] | {name: .strategy_name, trades: .total_trades, wr: .win_rate, pnl: .total_pnl}'
```

### "Daily report" (2 minutes)
```bash
# Run validation script
python scripts/validate_paper_trading.py

# Check Grafana dashboard
# Open: https://your-grafana.up.railway.app
```

### "Weekly analysis" (10 minutes)
```bash
# Get last 7 days of trades
curl "https://your-app.up.railway.app/api/performance/results?limit=1000&since=$(date -u -d '7 days ago' +%Y-%m-%dT%H:%M:%SZ)"

# Analyze in your notebook
# Calculate daily returns, Sharpe ratio, etc.
```

---

## 🎓 Learning Resources

1. **RAILWAY_PERFORMANCE_TRACKING_GUIDE.md** - Comprehensive guide with examples
2. **PAPER_TRADING_VALIDATION_GUIDE.md** - Detailed walkthrough
3. API Docs: `https://your-app.up.railway.app/docs`
4. Grafana Docs: https://grafana.com/docs/

---

**Last Updated**: February 11, 2026
**System**: Paper Trading Mode Active ✅
**Print this**: Yes - keep at your desk for quick reference
