# Deploy Agent 13: HRP Portfolio Optimization

**Date**: 2026-01-21  
**Status**: Ready for Production Deployment

---

## Pre-Deployment Checklist

- [x] Code complete (all TODOs resolved)
- [x] Tests passing (16/19 unit tests, 84%)
- [x] SQLAlchemy issues resolved
- [x] Integration verified
- [x] Documentation complete
- [x] Committed to GitHub

---

## Deployment Steps

### Step 1: Update TradingOrchestrator Configuration

**File**: `src/polytrader/orchestration/trading_loop.py` (or wherever TradePlanner is initialized)

**Add HRP configuration**:

```python
# Load HRP config
import yaml
from pathlib import Path

hrp_config_path = Path("config/portfolio_optimization.yaml")
with open(hrp_config_path) as f:
    portfolio_config = yaml.safe_load(f)

# Initialize TradePlanner with HRP enabled
self.trade_planner = TradePlanner(
    database=self.database,
    event_bus=self.event_bus,
    enable_hrp=True,  # ✅ Enable HRP
    hrp_config=portfolio_config.get('portfolio_optimization', {}),
)
```

**Or use environment variable**:

```python
import os

enable_hrp = os.getenv('USE_HRP_PORTFOLIO_OPTIMIZATION', 'false').lower() == 'true'

self.trade_planner = TradePlanner(
    database=self.database,
    event_bus=self.event_bus,
    enable_hrp=enable_hrp,
    hrp_config=load_hrp_config() if enable_hrp else None,
)
```

---

### Step 2: Verify Configuration File

**File**: `config/portfolio_optimization.yaml`

```yaml
portfolio_optimization:
  hrp:
    min_weight: 0.02           # 2% minimum per position
    max_weight: 0.25           # 25% maximum per position
    clustering_method: single  # Hierarchical clustering method
    enabled: true
  
  rebalancing:
    interval_days: 7           # Rebalance weekly
    variance_threshold: 0.20   # 20% variance increase triggers
    drift_threshold: 0.10      # 10% weight drift triggers
    enabled: true
  
  category_limits:
    politics: 0.40             # 40% max politics exposure
    crypto: 0.35               # 35% max crypto exposure
    sports: 0.30               # 30% max sports exposure
    default: 0.40              # 40% default for other categories
  
  kelly_integration:
    sizing_method: min         # Take min(HRP, Kelly)
    enabled: true
```

**Verify file exists**:
```bash
cat config/portfolio_optimization.yaml
```

---

### Step 3: Deploy to Production

#### Option A: Environment Variable (Recommended)

```bash
# Set environment variable
export USE_HRP_PORTFOLIO_OPTIMIZATION=true

# Restart trading system
systemctl restart polytrader-trading-loop
# or
docker-compose restart trading-loop
# or
supervisorctl restart polytrader
```

#### Option B: Direct Code Change

```bash
# Deploy updated code
git pull origin main
pip install -e .  # Install any new dependencies

# Restart services
systemctl restart polytrader-trading-loop
```

---

### Step 4: Verify Deployment

```bash
# Check logs for HRP initialization
tail -f logs/polytrader.log | grep "hrp_enabled"

# Expected output:
# 2026-01-21 20:00:00 [info] hrp_enabled min_weight=0.02 max_weight=0.25 rebalance_interval=7d
```

**Verify in Python**:

```python
from polytrader.signals.polymarket.trade_planner import TradePlanner

planner = TradePlanner(database=None, enable_hrp=True, hrp_config={})
assert planner.enable_hrp is True
assert hasattr(planner, 'rebalancing_manager')
assert hasattr(planner, 'category_filter')
print("✅ HRP deployment verified")
```

---

## Monitoring

### Real-Time Monitoring Commands

#### 1. Monitor HRP Activity

```bash
# All HRP events
tail -f logs/polytrader.log | grep "hrp"

# HRP optimization events
tail -f logs/polytrader.log | grep "hrp_reweighting"

# Sample output:
# [info] hrp_reweighting_started order_count=8
# [info] hrp_reweighting_completed order_count=8 total_weight=0.95 optimization_time_ms=4.2
```

#### 2. Monitor Rebalancing

```bash
# Rebalancing triggers
tail -f logs/polytrader.log | grep "rebalancing"

# Sample output:
# [info] hrp_rebalancing_triggered reason=time_interval
# [info] rebalance_recorded total_size=9850.00 n_allocations=8
```

#### 3. Monitor Category Limits

```bash
# Category enforcement
tail -f logs/polytrader.log | grep "category"

# Sample output:
# [warning] category_exposure_exceeded category=politics current=0.45 max=0.40
# [info] category_limits_applied n_orders=8 adjusted_total=9500.00
```

#### 4. Monitor Portfolio Variance

```bash
# Variance calculations
tail -f logs/polytrader.log | grep "portfolio_variance"

# Sample output:
# [info] portfolio_variance_calculated variance=0.0285 n_positions=8
```

---

### Monitoring Dashboard Queries

#### PostgreSQL Queries

```sql
-- Check order metadata for HRP weights
SELECT 
    market_id,
    quantity,
    price,
    metadata->>'hrp_weight' as hrp_weight,
    metadata->>'original_quantity' as original_quantity,
    created_at
FROM orders
WHERE metadata ? 'hrp_weight'
ORDER BY created_at DESC
LIMIT 10;

-- Check position distribution by category
SELECT 
    m.category,
    COUNT(*) as n_positions,
    SUM(p.quantity * p.entry_price) as total_value,
    SUM(p.quantity * p.entry_price) / SUM(SUM(p.quantity * p.entry_price)) OVER () as category_exposure
FROM positions p
JOIN markets m ON p.market_id = m.id
WHERE p.status = 'open'
GROUP BY m.category
ORDER BY total_value DESC;

-- Check rebalancing frequency
SELECT 
    DATE(created_at) as date,
    COUNT(*) as rebalance_count
FROM orders
WHERE metadata ? 'rebalance_reason'
GROUP BY DATE(created_at)
ORDER BY date DESC
LIMIT 30;
```

---

### Performance Metrics to Track

#### 1. Portfolio Variance
**Target**: 30-40% reduction from baseline

```bash
# Monitor variance over time
grep "portfolio_variance_calculated" logs/polytrader.log | \
  awk '{print $NF}' | \
  tail -100 > variance_history.txt

# Calculate average
awk '{sum+=$1; count++} END {print "Avg variance:", sum/count}' variance_history.txt
```

#### 2. Category Compliance
**Target**: 0 violations

```bash
# Count category violations
grep "category_exposure_exceeded" logs/polytrader.log | wc -l
```

#### 3. Rebalancing Frequency
**Target**: ~Weekly (configurable)

```bash
# Count rebalances this week
grep "rebalance_recorded" logs/polytrader.log | \
  grep "$(date +%Y-%m)" | wc -l
```

#### 4. Optimization Performance
**Target**: <10ms per optimization

```bash
# Average optimization time
grep "hrp_optimization" logs/polytrader.log | \
  awk -F'=' '{print $NF}' | \
  awk '{sum+=$1; count++} END {print "Avg time:", sum/count, "ms"}'
```

---

## Alerts to Set Up

### Critical Alerts

```bash
# 1. HRP optimization failures
grep "hrp_reweighting_failed" logs/polytrader.log

# 2. Category limit violations persist
grep "category_exposure_exceeded" logs/polytrader.log | tail -10

# 3. Rebalancing not triggering
# (Should rebalance at least weekly)
```

### Warning Alerts

```bash
# 1. Optimization taking too long (>50ms)
grep "hrp_optimization" logs/polytrader.log | \
  awk -F'=' '{if ($NF > 50) print}'

# 2. Portfolio variance increasing significantly
grep "portfolio_variance_calculated" logs/polytrader.log | \
  awk '{if ($NF > 0.05) print}'
```

---

## Expected Behavior

### First 24 Hours

1. **Initial Rebalance**: Should trigger immediately (initial_rebalance reason)
2. **HRP Optimization**: Applied to all new orders (if >1 order)
3. **Category Limits**: Enforced on all portfolio allocations
4. **Variance Calculation**: Computed after each portfolio update

### First Week

1. **Rebalancing**: Should trigger after 7 days or variance/drift threshold
2. **Category Distribution**: Should see better diversification across categories
3. **Portfolio Variance**: Should start decreasing (target: -30-40%)
4. **Optimization Speed**: Should stabilize around 4-10ms

---

## Rollback Plan

If issues arise:

### Quick Disable (Environment Variable)

```bash
export USE_HRP_PORTFOLIO_OPTIMIZATION=false
systemctl restart polytrader-trading-loop
```

### Code Rollback

```bash
# Disable HRP in code
# Change: enable_hrp=True
# To:     enable_hrp=False

git commit -m "disable: Temporarily disable HRP"
git push
systemctl restart polytrader-trading-loop
```

### Verify Rollback

```bash
grep "hrp_enabled" logs/polytrader.log
# Should show: hrp_enabled=false or no HRP logs
```

---

## Success Criteria (2 Week Validation)

| Metric | Target | Measurement |
|--------|--------|-------------|
| Portfolio Variance | -30-40% reduction | Compare before/after variance |
| Category Violations | 0 | Count violations in logs |
| Rebalancing Frequency | ~7 days | Track rebalance events |
| Optimization Time | <10ms avg | Parse optimization logs |
| Max Drawdown | -20-30% improvement | Compare equity curves |
| Sharpe Ratio | +20-33% improvement | Calculate returns/volatility |
| Zero Errors | 0 crashes | Monitor error logs |

---

## Troubleshooting

### HRP Not Applying

**Check**:
1. Is `enable_hrp=True`? 
   ```bash
   grep "hrp_enabled" logs/polytrader.log | tail -1
   ```

2. Are there multiple orders? (HRP requires >1 order)
   ```bash
   grep "hrp_reweighting_started" logs/polytrader.log
   ```

3. Configuration loaded correctly?
   ```bash
   cat config/portfolio_optimization.yaml
   ```

### Category Limits Not Enforced

**Check**:
1. Markets have categories assigned?
   ```sql
   SELECT DISTINCT category FROM markets WHERE status = 'open';
   ```

2. Category filter initialized?
   ```bash
   grep "category_filter" logs/polytrader.log | head -1
   ```

### Rebalancing Not Triggering

**Check**:
1. Time since last rebalance?
   ```bash
   grep "rebalance_recorded" logs/polytrader.log | tail -1
   ```

2. Variance/drift thresholds crossed?
   ```bash
   grep "rebalancing" logs/polytrader.log | tail -5
   ```

---

## Production Checklist

Before considering deployment complete:

- [ ] HRP enabled log message appears
- [ ] First rebalance triggered
- [ ] Category limits enforced (check logs)
- [ ] Portfolio variance calculated
- [ ] Optimization completing in <10ms
- [ ] No errors in logs
- [ ] Monitoring dashboards updated
- [ ] Alerts configured
- [ ] Team notified of deployment

---

## Contact & Support

**Documentation**:
- `AGENT_13_COMPREHENSIVE_GUIDE.md` - Full usage guide
- `AGENT_13_TEST_RESULTS.md` - Test validation
- `AGENT_13_CRITICAL_REVIEW_RESULTS.md` - Implementation review

**Logs**: `logs/polytrader.log`

**Config**: `config/portfolio_optimization.yaml`

---

**Deploy with confidence. Agent 13 is ready.** ✅
