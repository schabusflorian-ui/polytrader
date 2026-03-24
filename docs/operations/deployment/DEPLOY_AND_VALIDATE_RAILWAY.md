# Deploy and Validate Paper Trading on Railway - Step by Step

**Time estimate**: 30 minutes to deploy + 24 hours to validate

---

## Phase 1: Pre-Deployment (5 minutes)

### Step 1: Verify Local Tests Pass

Before deploying, ensure tests are passing locally:

```bash
cd /Users/florianschabus/polytrader

# Run quick smoke tests
pytest tests/unit/test_kelly_sizing.py -v

# Or run full Phase 2 integration tests
pytest tests/integration/ -v
```

Expected output: `✓ all tests passed`

### Step 2: Check Git Status

```bash
# Ensure all changes are committed
git status

# Should show: "nothing to commit, working tree clean"

# Check your branch
git branch --show-current
# Should show: "main"

# Check recent commits
git log --oneline -3
# Should show recent work
```

### Step 3: Verify Railway is Connected

```bash
# Check Railway is installed
railway --version

# Check you're logged in
railway list

# Should show your projects
```

If not logged in:
```bash
railway login
# Follow the browser prompt
```

---

## Phase 2: Deploy to Railway (10 minutes)

### Step 1: Push Code

```bash
# Make sure all changes are committed first
git add -A
git commit -m "feat: deploy paper trading validation to Railway"

# If no changes:
git log --oneline -1
# Just push without committing
```

### Step 2: Deploy

```bash
# Push to Railway (triggers auto-deploy)
git push railway main

# Watch the deployment
railway logs

# You should see:
# [2026-02-11 10:00:00] Building Docker image...
# [2026-02-11 10:01:30] Docker image built successfully
# [2026-02-11 10:02:00] Starting services...
# [2026-02-11 10:02:15] API service started on port 8000
# [2026-02-11 10:02:20] Trading loop service started
```

### Step 3: Verify Deployment

```bash
# Check deployment status
railway status

# Get the app URL
railway domain

# Should output something like:
# https://polytrader-prod-abc123.up.railway.app
```

Save this URL - you'll use it repeatedly:
```bash
# Save to environment variable for easy access
export RAILWAY_URL="https://polytrader-prod-abc123.up.railway.app"
echo $RAILWAY_URL
```

---

## Phase 3: Immediate Validation (Next 30 minutes after deploy)

### Step 1: Check API Health (0-5 min)

```bash
# Simple health check
curl $RAILWAY_URL/api/health/live

# Expected response:
# {"status":"ok"}
```

If this fails:
- Check logs: `railway logs`
- Wait 30 seconds and retry (app may still be starting)

### Step 2: Verify Trading Loop Started (5-10 min)

```bash
# Check if trading loop is running
railway logs --service paper-trading --tail 50

# Look for these messages:
# "Starting trading loop..."
# "Loaded strategies..."
# "Connected to database..."
# "Starting signal generation..."
```

If you see errors:
- Database connection issues
- Strategy initialization errors
- Permission problems

Contact support if errors persist.

### Step 3: Check Initial Data (10-15 min)

```bash
# Check if any strategies are registered
curl $RAILWAY_URL/api/performance/strategies

# Expected response (after 5-10 min):
# [
#   {
#     "strategy_name": "value_based_market_selection",
#     "total_signals": 0,
#     "total_trades": 0,
#     ...
#   }
# ]
```

If empty: Wait 10 more minutes. Systems need time to initialize.

### Step 4: Run Validation Script (15-20 min)

```bash
# Run the validation script
python scripts/validate_paper_trading.py

# This checks:
# 1. API connectivity
# 2. Database connectivity
# 3. Strategy status
# 4. Data collection
# 5. Metrics availability
```

Expected output:
```
Results: 7/7 checks passed ✓

✓ API Health: PASS
✓ Strategies: PASS
✓ Health Metrics: PASS
✓ Recent Results: PASS (or warning if no data yet)
✓ Prometheus Metrics: PASS
✓ Data Recency: PASS (or warning if just started)
✓ Performance: PASS
```

### Step 5: Manual API Check (20-25 min)

```bash
# Create a quick health check script
cat > /tmp/check_trading.sh << 'EOF'
#!/bin/bash
URL="$1"

echo "=== Trading Status ==="
echo ""

echo "Strategies:"
curl -s $URL/api/performance/strategies | jq '.[] | {name: .strategy_name, signals: .total_signals, trades: .total_trades}'

echo ""
echo "Health:"
curl -s $URL/api/performance/health | jq '.[] | {name: .strategy_name, status: .status, errors: .error_count}'

echo ""
echo "Recent Results:"
curl -s $URL/api/performance/results?limit=5 | jq '.[] | {strategy: .strategy_name, timestamp: .timestamp, latency: .execution_latency_ms}' | head -20

echo ""
EOF

chmod +x /tmp/check_trading.sh
/tmp/check_trading.sh $RAILWAY_URL
```

### Step 6: Verify Paper Trading Mode (25-30 min)

```bash
# Confirm paper trading is enabled
curl -s $RAILWAY_URL/api/settings | jq '.paper_trading'

# Should return:
# true
```

✅ If all checks passed, you're ready to monitor!

---

## Phase 4: First Hour Monitoring (Next 1 hour)

### Every 10 Minutes

```bash
# Quick status check
echo "=== $(date) ==="
curl -s $RAILWAY_URL/api/performance/strategies | jq '.[] | {name: .strategy_name, signals: .total_signals, trades: .total_trades, wr: .win_rate}'
```

Expected progression:
- **0-10 min**: Signals may be 0, that's normal
- **10-20 min**: Signals > 0, trades still ramping up
- **20-30 min**: Trades > 10, win rate stabilizing
- **30-60 min**: Normal operation with consistent signal flow

### Log in to Grafana (optional, if configured)

```bash
# Get Grafana URL
railway domain --service grafana

# Default credentials:
# Username: admin
# Password: admin (CHANGE IMMEDIATELY)

# Navigate to Dashboards > PnL Dashboard
# You may see initial data appearing
```

### Check for Any Errors

```bash
# Monitor error rate
while true; do
  echo "=== $(date) ==="
  curl -s $RAILWAY_URL/api/performance/health | jq '.[] | {strategy: .strategy_name, errors: .error_count}'
  sleep 60
done
```

---

## Phase 5: First 24 Hours (Continuous Monitoring)

### Hour 0-4: Initialization & Ramp Up

**What to expect:**
- Trading loop initializes
- First signals generated
- First trades executed
- Latency stabilizes

**What to check:**
```bash
# Every hour, run this:
python scripts/validate_paper_trading.py

# Check specific strategy:
curl -s $RAILWAY_URL/api/performance/strategies/value_based_market_selection | jq '.'

# Monitor logs for errors:
railway logs --tail 100
```

**Red flags:**
- No signals generated after 30 min → Check logs
- High error rate (>0%) → Investigate errors
- Latency >200ms → Monitor but may be normal

### Hour 4-12: Pattern Recognition

**What to expect:**
- Consistent signal generation
- Positive or neutral PnL
- Latency <50ms P95
- No error spikes

**What to check every 2 hours:**
```bash
# Get current stats
curl -s $RAILWAY_URL/api/performance/strategies | jq '.[] | {
  strategy: .strategy_name,
  total_trades: .total_trades,
  win_rate: (.win_rate * 100 | round | tostring) + "%",
  total_pnl: ("$" + (.total_pnl | tostring)),
  avg_pnl: ("$" + (.average_pnl | tostring))
}'
```

**Red flags:**
- Win rate <50% → Review signal quality
- Negative PnL after 6+ hours → Investigate
- Increasing latency → Check database

### Hour 12-24: Stability Validation

**What to expect:**
- Stable performance metrics
- Clear patterns in strategy behavior
- Reliable data collection
- Zero critical errors

**Final checklist:**
```bash
# Get 24-hour summary
echo "=== 24-Hour Summary ==="
curl -s $RAILWAY_URL/api/performance/strategies | jq '.[] | {
  strategy: .strategy_name,
  signals: .total_signals,
  trades: .total_trades,
  profitable: .profitable_trades,
  win_rate: (.win_rate * 100 | round),
  total_pnl: (.total_pnl | round)
}'

echo ""
echo "Health Status:"
curl -s $RAILWAY_URL/api/performance/health | jq '.[] | {
  strategy: .strategy_name,
  status: .status,
  error_rate: ((.error_count / .total_executions * 100) | round | tostring) + "%",
  avg_latency_ms: (.average_latency_ms | round)
}'
```

---

## Common Issues and Solutions

### Issue: "Connection refused" on API calls

**Cause**: App hasn't finished starting yet

**Solution**:
```bash
# Wait a bit longer
sleep 30
curl $RAILWAY_URL/api/health/live

# Check deployment logs
railway logs --tail 50
```

### Issue: API returns 500 errors

**Cause**: Database connection issue or startup failure

**Solution**:
```bash
# Check database connection
railway logs --service api | grep -i database

# Check if database is running
railway list  # Should show both API and Database services

# If database isn't running, restart:
railway redeploy --service database
```

### Issue: No trades being executed

**Cause**: Signals not being generated or validation failing

**Solution**:
```bash
# Check if signals are generating
curl -s $RAILWAY_URL/api/performance/strategies | jq '.[].total_signals'
# Should be > 0 after 10-20 min

# If 0, check logs for strategy errors:
railway logs --service paper-trading | grep -i "error\|exception"

# Check risk validation isn't rejecting trades:
railway logs | grep -i "kelly\|validation"
```

### Issue: High latency (>100ms)

**Cause**: Database performance or resource constraints

**Solution**:
```bash
# Check resource usage in Railway dashboard
# If memory/CPU at >80%, scale up:
railway scale --cpu 2 --memory 2048

# Or check for slow database queries:
railroad logs --service api | grep "slow query"
```

### Issue: Win rate below 50%

**Cause**: Signal quality issues or market conditions

**Solution**:
```bash
# Review recent trades
curl -s $RAILWAY_URL/api/performance/results?limit=20 | jq '.[] | {
  strategy: .strategy_name,
  timestamp: .timestamp,
  confidence: .confidence,
  outcome: .metadata.outcome
}'

# Analysis:
# - Are confidence scores low?
# - Is there a pattern in losses?
# - Are specific markets causing issues?
```

---

## Success Criteria - 24 Hour Check

After 24 hours, your system should have:

✅ **API Endpoints**: All responding correctly
- Health endpoint: <100ms
- Performance endpoint: <200ms
- No 500 errors

✅ **Data Collection**: Trading data being recorded
- Total trades: 50+
- Total signals: 100+
- Error count: 0

✅ **Trading Performance**: Positive indicators
- Win rate: 55%+ (or monitoring if below)
- Total PnL: >0 (or small negative acceptable)
- No persistent negative trends

✅ **System Health**: Infrastructure stable
- Error rate: <0.1%
- Latency P95: <50ms
- Database: healthy
- Memory: stable

✅ **Monitoring**: Ready for long-term observation
- Grafana dashboard: Data flowing
- API metrics: Collecting
- Web UI: Responsive

---

## Next Steps

### If validation successful:
1. **Set up monitoring** → Configure Grafana alerts
2. **Daily reviews** → Run validation script daily
3. **Weekly analysis** → Check performance trends
4. **Optimize if needed** → Adjust parameters based on results
5. **Plan live trading** → When confident (1-2 weeks in)

### If issues found:
1. **Investigate** → Check logs and metrics
2. **Fix** → Apply fixes locally, test, redeploy
3. **Validate again** → Re-run validation script
4. **Document** → Note what was wrong and how you fixed it

---

## Monitoring Command Cheat Sheet

```bash
# Quick health check
curl $RAILWAY_URL/api/health/live

# Full validation
python scripts/validate_paper_trading.py

# Watch logs in real-time
railway logs --follow

# Get specific service logs
railway logs --service paper-trading
railway logs --service api

# Check deployment status
railway status

# Restart services
railway redeploy

# View environment variables
railway variables

# SSH into service (if needed)
railway shell
```

---

## Support Contacts

**If something breaks:**

1. Check logs first: `railway logs`
2. Run validation: `python scripts/validate_paper_trading.py`
3. Investigate specific errors (see Common Issues section)
4. Contact: polytrader-support or check CLAUDE.md for escalation

---

**You're ready to deploy! Good luck! 🚀**

Last Updated: February 11, 2026
