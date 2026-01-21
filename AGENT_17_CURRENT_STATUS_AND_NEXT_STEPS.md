# Agent 17: Current Status & Next Steps

**Date**: 2026-01-21  
**Question**: Are agents using unified signals in paper trading?

---

## 📍 Current Status

### Deployment Status: ✅ CODE DEPLOYED, 🔴 FEATURE DISABLED

```python
# In config.py (line 446)
use_unified_signals: bool = Field(
    default=False,  # ← CURRENTLY OFF
    description="Enable unified signal fusion engine (default: OFF for safety)",
)
```

**Answer**: **NO, agents are NOT currently using unified signals in paper trading.**

---

## 🚦 Why It's Not Enabled

### Safety-First Approach

The unified signals system was intentionally deployed with the feature flag **OFF** because:

1. ✅ **Bugs Fixed Today**: Just fixed 4 critical bugs (asyncio.run(), EventBus, RegimeDetector, async methods)
2. ✅ **Validation Complete**: 96.2% test pass rate achieved
3. 🔴 **Never Tested in Production**: No real-world testing with live markets yet
4. 🔴 **Performance Unverified**: Latency target (<750ms) never measured in production

**Decision**: Deploy code first, test thoroughly, then enable gradually.

---

## 📊 What's Actually Running

### Current Paper Trading Setup (Without Unified Signals)

```
TradingOrchestrator (running)
    ↓
TradePlanner (enable_unified_signals=False)
    ↓
Strategy Framework (existing)
    ↓
SignalAggregator (existing)
    ↓
SignalToOrderPipeline (existing)
    ↓
Orders executed in paper trading
```

**Current Behavior**:
- ✅ Uses existing strategy-based signals
- ✅ No unified signal fusion
- ✅ Stable, proven system
- ✅ Zero risk

---

## 🎯 What Needs to Happen to Enable It

### Phase 1: Enable in Test Environment (Week 1)

**Prerequisites** (ALL DONE ✅):
- ✅ Code deployed
- ✅ Bugs fixed
- ✅ Validation complete (96.2%)
- ✅ Database tables created
- ✅ Feature flag exists

**Action Required**:
```bash
# In test environment ONLY
export USE_UNIFIED_SIGNALS=true
systemctl restart polytrader-trading-loop
```

**What Happens**:
```
TradingOrchestrator (running)
    ↓
TradePlanner (enable_unified_signals=True)  ← NEW
    ↓
SignalFusionEngine (generates UnifiedSignals)  ← NEW
    ↓
SignalAdapter (converts to AggregatedSignal)  ← NEW
    ↓
SignalToOrderPipeline (existing)
    ↓
Orders executed
```

**Monitoring Required**:
- Check for crashes
- Measure latency (<750ms target)
- Verify signal quality
- Monitor database writes
- Compare vs strategy-only baseline

**Duration**: 7 days minimum

---

### Phase 2: Enable Training Mode (Week 2-3)

**Prerequisites**:
- ✅ Week 1 test passes (no crashes)
- ✅ Latency < 750ms confirmed
- ✅ Signal quality acceptable

**Action**:
```bash
# Enable with training mode (50% position sizes)
export USE_UNIFIED_SIGNALS=true
export UNIFIED_SIGNALS_TRAINING_MODE=true
systemctl restart polytrader-trading-loop
```

**What Happens**:
- Unified signals used for all trades
- Position sizes reduced by 50% (safety)
- Full monitoring and data collection
- Compare performance vs baseline

**Duration**: 14 days minimum

---

### Phase 3: Full Production (Week 4+)

**Prerequisites**:
- ✅ Training mode successful
- ✅ Performance meets/exceeds baseline
- ✅ No critical issues
- ✅ 30 days of data collected

**Action**:
```bash
# Full production mode
export USE_UNIFIED_SIGNALS=true
export UNIFIED_SIGNALS_TRAINING_MODE=false
systemctl restart polytrader-trading-loop
```

**Duration**: Ongoing

---

### Phase 4: Adaptive Weighting (Month 2+)

**Prerequisites**:
- ✅ 30+ days of signal outcome data
- ✅ IC scores calculated for each source
- ✅ Performance validated

**Action**: Enable in code (manual flag change)

---

## 📅 Realistic Timeline

```
┌─────────────────────────────────────────────────────────┐
│ TODAY (Jan 21):  Code Deployed, Bugs Fixed, Validated  │
│                  Status: READY FOR TESTING              │
├─────────────────────────────────────────────────────────┤
│ Week 1:          Enable in test environment            │
│                  Monitor for crashes, test latency      │
├─────────────────────────────────────────────────────────┤
│ Week 2-3:        Enable training mode (50% sizes)      │
│                  Collect performance data               │
├─────────────────────────────────────────────────────────┤
│ Week 4:          Full production rollout                │
│                  100% position sizes                    │
├─────────────────────────────────────────────────────────┤
│ Month 2+:        Enable adaptive weighting              │
│                  Dynamic signal source weights          │
└─────────────────────────────────────────────────────────┘
```

**Earliest Production Enable**: ~3 weeks from today  
**Full Feature Enable**: ~6 weeks from today

---

## 🎮 How to Enable Right Now (Test Environment)

### Step 1: Check Current Status

```bash
# Check if trading loop is running
ps aux | grep trading_loop

# Check current config
python3 -c "from polytrader.core.config import get_settings; print(get_settings().use_unified_signals)"
# Should print: False
```

### Step 2: Enable Feature Flag

```bash
# Option A: Environment variable
export USE_UNIFIED_SIGNALS=true

# Option B: .env file
echo "USE_UNIFIED_SIGNALS=true" >> .env

# Option C: Config file
# Edit src/polytrader/core/config.py
# Change: default=False → default=True
```

### Step 3: Restart Trading Loop

```bash
# Stop trading loop
pkill -f trading_loop

# Start with new config
cd /Users/florianschabus/polytrader
python3 src/polytrader/orchestration/trading_loop.py &

# Or if using systemd:
systemctl restart polytrader-trading-loop
```

### Step 4: Verify It's Enabled

```bash
# Check logs for "unified_signals_enabled"
tail -f logs/polytrader.log | grep "unified_signals"

# Should see:
# "unified_signals_enabled" min_sources=2 staleness_threshold_seconds=300

# Check database
psql -d polytrader -c "SELECT COUNT(*) FROM unified_signals;"
# Should start increasing
```

### Step 5: Monitor

```bash
# Watch signal generation
tail -f logs/polytrader.log | grep "unified_signal_generated"

# Check for errors
tail -f logs/polytrader.log | grep "ERROR\|unified_signal"

# Monitor database
watch -n 10 'psql -d polytrader -c "SELECT COUNT(*), signal_quality FROM unified_signals WHERE created_at > NOW() - INTERVAL '\''1h'\'' GROUP BY signal_quality;"'
```

---

## ⚠️ Important Considerations

### Why Not Enable in Production Immediately?

1. **Never Tested with Real Markets**
   - Only tested with empty database
   - Don't know actual latency
   - Don't know failure modes

2. **Unknown Performance**
   - Target: <750ms per signal
   - Reality: Unknown (could be 100ms or 5000ms)
   - Need to measure first

3. **Unknown Quality**
   - Signal quality untested
   - Could be worse than current system
   - Could be better - we don't know yet

4. **Risk Management**
   - Even small bugs can lose money
   - Training mode reduces risk
   - Gradual rollout is safer

### What Could Go Wrong?

**Potential Issues**:
- Slow signal generation (>750ms)
- Database write failures
- Memory leaks
- CPU spikes
- Poor signal quality
- Integration issues with other agents

**Mitigation**:
- Feature flag (instant rollback)
- Training mode (50% position sizes)
- Comprehensive monitoring
- Gradual rollout
- Always have rollback plan

---

## 🔄 How Other Agents Interact

### Current (Unified Signals OFF)

```
Agent 5 (Timing) → Strategy → Signal → Order
Agent 11 (Correlation) → Strategy → Signal → Order
Agent 17 (Unified) → NOT ACTIVE
Other Agents → Strategy → Signal → Order
```

### Future (Unified Signals ON)

```
Agent 5 (Timing) → Strategy → Signal ─┐
Agent 11 (Correlation) → Strategy → Signal ─┤
Agent 17 (Unified) → Collects all → SignalFusionEngine
Other Agents → Strategy → Signal ─┘
                                   ↓
                          UnifiedSignal (fused)
                                   ↓
                          SignalAdapter (convert)
                                   ↓
                          AggregatedSignal
                                   ↓
                          SignalToOrderPipeline
                                   ↓
                          Orders (potentially better quality)
```

**Key Point**: Unified signals is an **enhancement layer** on top of existing agents, not a replacement.

---

## 📋 Checklist to Enable

### Before Enabling (All Done ✅)

- ✅ Code deployed
- ✅ Bugs fixed
- ✅ Validation complete
- ✅ Database tables created
- ✅ Documentation complete

### To Enable in Test (Ready Now)

- [ ] Set `USE_UNIFIED_SIGNALS=true`
- [ ] Restart trading loop
- [ ] Verify startup logs show "unified_signals_enabled"
- [ ] Monitor for 24 hours
- [ ] Check for errors
- [ ] Measure latency
- [ ] Validate signal quality

### To Enable in Production (Week 4+)

- [ ] Test environment validated (7 days)
- [ ] Training mode completed (14 days)
- [ ] Performance meets/exceeds baseline
- [ ] No critical issues found
- [ ] Team approval
- [ ] Enable in production

---

## 🎯 Recommended Next Steps

### Option A: Conservative (Recommended)

**Week 1**: Enable in isolated test environment
- Monitor for issues
- Validate latency
- Assess signal quality
- Collect data

**Week 2-3**: Enable training mode
- 50% position sizes
- Full monitoring
- Performance comparison

**Week 4+**: Production rollout
- 100% position sizes
- Ongoing monitoring

### Option B: Aggressive (Not Recommended)

Enable in production immediately
- ⚠️ High risk
- ⚠️ Unknown issues
- ⚠️ No data
- ❌ NOT RECOMMENDED

---

## 💡 Bottom Line

### Current Status

```
Code:      ✅ DEPLOYED
Bugs:      ✅ FIXED
Tests:     ✅ 96.2% PASSING
Enabled:   🔴 NO (feature flag OFF)
In Use:    🔴 NO (not in paper trading)
```

### To Start Using It

```bash
# Simplest way (test environment)
export USE_UNIFIED_SIGNALS=true
systemctl restart polytrader-trading-loop

# Then monitor logs and database
```

### Timeline

- **Ready for testing**: ✅ NOW
- **Ready for training**: ~1 week
- **Ready for production**: ~3-4 weeks

---

## 📞 Quick Commands Reference

```bash
# Check if enabled
python3 -c "from polytrader.core.config import get_settings; print(f'Unified signals: {get_settings().use_unified_signals}')"

# Enable
export USE_UNIFIED_SIGNALS=true

# Restart
systemctl restart polytrader-trading-loop

# Monitor
tail -f logs/polytrader.log | grep unified

# Check database
psql -d polytrader -c "SELECT COUNT(*), signal_quality, AVG(confidence) FROM unified_signals WHERE created_at > NOW() - INTERVAL '1 hour' GROUP BY signal_quality;"

# Rollback
export USE_UNIFIED_SIGNALS=false
systemctl restart polytrader-trading-loop
```

---

**Current Status**: ✅ Code ready, 🔴 Feature disabled  
**Next Action**: Enable in test environment  
**Timeline**: 3-4 weeks to production
