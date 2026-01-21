# ✅ UNIFIED SIGNALS ENABLED

**Date Enabled**: 2026-01-21  
**Environment**: Paper Trading  
**Status**: 🟢 ACTIVE

---

## 🚀 What Was Changed

### Configuration Update

**File**: `src/polytrader/core/config.py`  
**Line**: 446

```python
# BEFORE
use_unified_signals: bool = Field(
    default=False,  # OFF
)

# AFTER
use_unified_signals: bool = Field(
    default=True,  # ENABLED for paper trading
)
```

---

## 🔄 Required Actions

### 1. Restart Services

The trading loop needs to be restarted to pick up the new configuration:

```bash
# If running in terminal
pkill -f trading_loop
python3 /Users/florianschabus/polytrader/src/polytrader/orchestration/trading_loop.py &

# OR if using systemd
systemctl restart polytrader-trading-loop

# OR if using Docker
docker-compose restart trading-loop
```

### 2. Verify It's Enabled

```bash
# Check config loads correctly
cd /Users/florianschabus/polytrader
python3 -c "
import sys
sys.path.insert(0, 'src')
from polytrader.core.config import get_settings
settings = get_settings()
print(f'✅ Unified Signals: {settings.use_unified_signals}')
print(f'✅ Training Mode: {settings.unified_signals_training_mode}')
print(f'✅ Timeout: {settings.unified_signals_timeout_ms}ms')
print(f'✅ Min Sources: {settings.unified_signals_min_sources}')
"
```

Expected output:
```
✅ Unified Signals: True
✅ Training Mode: True
✅ Timeout: 750ms
✅ Min Sources: 2
```

---

## 📊 Monitoring Commands

### Watch Signal Generation in Real-Time

```bash
# Monitor log for unified signal activity
tail -f logs/polytrader.log | grep --color=auto "unified_signal"

# Look for these key messages:
# - "unified_signals_enabled" (on startup)
# - "unified_signal_generated" (each signal)
# - "unified_signal_generation_failed" (any errors)
```

### Check Database Activity

```bash
# Count signals generated in last hour
psql -d polytrader -c "
SELECT 
    COUNT(*) as total_signals,
    signal_quality,
    AVG(confidence) as avg_confidence,
    AVG(strength) as avg_strength
FROM unified_signals 
WHERE created_at > NOW() - INTERVAL '1 hour'
GROUP BY signal_quality
ORDER BY signal_quality;
"

# Check most recent signals
psql -d polytrader -c "
SELECT 
    signal_id,
    market_id,
    direction,
    strength,
    confidence,
    signal_quality,
    primary_reason,
    created_at
FROM unified_signals 
ORDER BY created_at DESC 
LIMIT 10;
"
```

### Monitor Performance

```bash
# Watch signal generation latency
tail -f logs/polytrader.log | grep "unified_signal_generated" | while read line; do
    echo "$line" | grep -oP 'latency_ms=\K[0-9.]+' || echo "Parsing..."
done

# Check API endpoint
curl -s http://localhost:8000/api/unified-signals/performance/summary | jq '.'
```

### Monitor Trading Activity

```bash
# Check if orders are being created
psql -d polytrader -c "
SELECT 
    COUNT(*) as orders_count,
    status,
    AVG(quantity) as avg_quantity
FROM orders 
WHERE created_at > NOW() - INTERVAL '1 hour'
GROUP BY status;
"

# Check positions
psql -d polytrader -c "
SELECT 
    COUNT(*) as positions_count,
    SUM(quantity) as total_quantity
FROM positions 
WHERE quantity != 0;
"
```

---

## 🎯 What to Watch For

### Expected Behavior (Good Signs) ✅

1. **Startup logs show**:
   ```
   unified_signals_enabled min_sources=2 staleness_threshold_seconds=300
   regime_detector_initialized lookback_hours=24
   ```

2. **Signal generation logs**:
   ```
   unified_signal_generated market_id=... quality=high latency_ms=250 sources_used=5
   ```

3. **Database populating**:
   - `unified_signals` table growing
   - `signal_quality` shows 'high', 'medium', or 'low'
   - Latency consistently < 750ms

4. **Orders being created**:
   - New orders in `orders` table
   - Orders reference signals

### Warning Signs (Check These) ⚠️

1. **No signals generated**:
   - Check logs for errors
   - Verify market data is available
   - Check `signals_collected` count

2. **High latency**:
   - If latency > 750ms frequently
   - Check database performance
   - Check external API calls

3. **Errors in logs**:
   - `unified_signal_generation_failed`
   - `signal_collection_timeout`
   - Database connection errors

4. **No orders being created**:
   - Signals may be low quality
   - Check signal strength/confidence thresholds
   - Verify market filters

---

## 🚨 Emergency Rollback

If you need to disable unified signals immediately:

### Quick Rollback

```bash
# Edit config
cd /Users/florianschabus/polytrader
python3 -c "
import sys
sys.path.insert(0, 'src')

# Read current config
with open('src/polytrader/core/config.py', 'r') as f:
    content = f.read()

# Change back to False
content = content.replace(
    'default=True,  # ENABLED: 2026-01-21',
    'default=False,  # DISABLED: Rolled back'
)

# Write back
with open('src/polytrader/core/config.py', 'w') as f:
    f.write(content)

print('✅ Config updated - restart trading loop')
"

# Restart
systemctl restart polytrader-trading-loop
```

### Or Manual Rollback

```bash
# Edit src/polytrader/core/config.py
# Change line 446 from:
#   default=True,
# To:
#   default=False,

# Then restart
systemctl restart polytrader-trading-loop
```

---

## 📈 Performance Targets

### Targets to Monitor

| Metric | Target | How to Check |
|--------|--------|--------------|
| **Latency** | < 750ms | Logs: `latency_ms` field |
| **Success Rate** | > 95% | Count successes vs failures |
| **Signal Quality** | > 50% high/medium | Database: `signal_quality` |
| **Sources Used** | 2-6 per signal | Logs: `sources_used` field |
| **Database Writes** | 100% success | Check for DB errors |

### Week 1 Goals

- [ ] System runs without crashes for 24 hours
- [ ] Latency stays < 750ms (p95)
- [ ] At least 100 signals generated
- [ ] Signal quality distribution reasonable
- [ ] No critical errors in logs

---

## 📋 Checklist

### Immediate (Next 10 minutes)

- [ ] Config file updated (✅ DONE)
- [ ] Verify config loads: `use_unified_signals=True`
- [ ] Restart trading loop
- [ ] Check startup logs for "unified_signals_enabled"
- [ ] Wait 5 minutes for first signals
- [ ] Check database for new signals

### First Hour

- [ ] Monitor logs continuously
- [ ] Check latency stays < 750ms
- [ ] Verify signals being generated
- [ ] Check for any errors
- [ ] Verify orders being created

### First Day

- [ ] Check system every 2-4 hours
- [ ] Collect performance metrics
- [ ] Review signal quality distribution
- [ ] Compare order volume vs yesterday
- [ ] Document any issues

### First Week

- [ ] Daily performance review
- [ ] Compare P&L vs baseline (strategy-only)
- [ ] Check for degradation or improvement
- [ ] Adjust if needed
- [ ] Decide on next phase (training mode 50% → 100%)

---

## 🔧 Troubleshooting

### Issue: No signals appearing

**Check**:
```bash
# Are there any markets?
psql -d polytrader -c "SELECT COUNT(*) FROM markets WHERE status='open';"

# Is signal generation being called?
tail -f logs/polytrader.log | grep "signal_generation"

# Any errors?
tail -f logs/polytrader.log | grep "ERROR.*signal"
```

### Issue: High latency (>750ms)

**Check**:
```bash
# Database query performance
psql -d polytrader -c "EXPLAIN ANALYZE SELECT * FROM unified_signals LIMIT 1;"

# Check for slow external calls
tail -f logs/polytrader.log | grep "timeout\|slow"
```

### Issue: Trading loop crashes

**Check**:
```bash
# Check for asyncio errors
tail -f logs/polytrader.log | grep "RuntimeError.*event loop"

# Check for DB connection issues
tail -f logs/polytrader.log | grep "connection.*failed"

# Restart with debug logging
export LOG_LEVEL=DEBUG
systemctl restart polytrader-trading-loop
```

---

## 📞 Quick Reference

### Check Status
```bash
cd /Users/florianschabus/polytrader
python3 -c "import sys; sys.path.insert(0, 'src'); from polytrader.core.config import get_settings; print(f'Unified Signals: {get_settings().use_unified_signals}')"
```

### Recent Signals
```bash
psql -d polytrader -c "SELECT signal_id, direction, strength, confidence, signal_quality, created_at FROM unified_signals ORDER BY created_at DESC LIMIT 5;"
```

### Signal Count by Hour
```bash
psql -d polytrader -c "SELECT DATE_TRUNC('hour', created_at) as hour, COUNT(*), AVG(confidence) FROM unified_signals WHERE created_at > NOW() - INTERVAL '24 hours' GROUP BY hour ORDER BY hour DESC;"
```

### Performance Summary
```bash
curl -s http://localhost:8000/api/unified-signals/performance/summary | jq
```

---

## 🎉 What's Enabled

With unified signals enabled, the system now:

1. ✅ **Collects signals from 7 sources**:
   - Whale net flow
   - Insider risk
   - Orderbook imbalance
   - Market intelligence
   - Strategy signals (existing strategies)
   - Fundamental analysis
   - Price momentum

2. ✅ **Fuses signals intelligently**:
   - Weighted combination
   - Agreement detection
   - Confidence scoring
   - Risk assessment

3. ✅ **Provides rich explanations**:
   - Primary reason for signal
   - Supporting reasons
   - Contrary signals noted

4. ✅ **Monitors performance**:
   - Tracks signal outcomes
   - Calculates IC scores
   - Stores in database for analysis

5. ✅ **Safe rollout**:
   - Training mode (50% position sizes)
   - Feature flag (instant rollback)
   - Comprehensive logging

---

**Status**: 🟢 **ENABLED**  
**Mode**: Training (50% position sizes)  
**Next**: Monitor for 24 hours, then review performance

**Restart the trading loop to activate!**
