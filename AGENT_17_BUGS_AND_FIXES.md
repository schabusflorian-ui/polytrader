# Agent 17: Bugs & Required Fixes

**Date**: 2026-01-19  
**Status**: 🔴 **CRITICAL BUGS FOUND - MUST FIX BEFORE ENABLING**

---

## 🔴 Critical Bug #1: asyncio.run() in Running Event Loop

### Location
- **File**: `src/polytrader/signals/polymarket/trade_planner.py`
- **Line**: 607
- **Method**: `_plan_trades_new_framework()`

### The Bug
```python
# Line 607
unified_signal = asyncio.run(
    self.signal_fusion_engine.generate_unified_signal(
        market_id=market.id,
        outcome_id=outcome.id,
        timeout_ms=750,
    )
)
```

### Why It's Broken
- `_plan_trades_new_framework()` is a **sync method** (`def`, not `async def`)
- But `TradingOrchestrator` runs in async context (`async def run()`)
- `asyncio.run()` fails with: `RuntimeError: asyncio.run() cannot be called from a running event loop`
- **Result**: Immediate crash when `USE_UNIFIED_SIGNALS=true`

### The Fix (3 Options)

#### Option A: Make Method Async (RECOMMENDED)
```python
# Change method signature
async def _plan_trades_new_framework(  # Add 'async'
    self,
    markets: list[Market],
    account_equity: Decimal,
    max_trades: int,
    min_signal_strength: float,
) -> list[Order]:
    ...
    # Then just await
    unified_signal = await self.signal_fusion_engine.generate_unified_signal(
        market_id=market.id,
        outcome_id=outcome.id,
        timeout_ms=750,
    )
    
# Also update caller
async def plan_trades(...):  # Make this async too
    ...
    return await self._plan_trades_new_framework(...)  # Await the call
```

#### Option B: Proper Loop Detection
```python
# Check for running loop
import asyncio

try:
    loop = asyncio.get_running_loop()
    # We're in async context - can't use asyncio.run()
    # Instead, run synchronously or use asyncio.create_task()
    unified_signal = await self.signal_fusion_engine.generate_unified_signal(...)
except RuntimeError:
    # No running loop - safe to use asyncio.run()
    unified_signal = asyncio.run(
        self.signal_fusion_engine.generate_unified_signal(...)
    )
```

#### Option C: Run in Thread
```python
# Run async code in thread (preserves sync interface)
import asyncio

def _generate_unified_signal_sync(self, market_id, outcome_id):
    """Synchronous wrapper for async signal generation."""
    return asyncio.run(
        self.signal_fusion_engine.generate_unified_signal(
            market_id=market_id,
            outcome_id=outcome_id,
            timeout_ms=750,
        )
    )

# Use it
try:
    unified_signal = self._generate_unified_signal_sync(market.id, outcome.id)
except RuntimeError:
    # Event loop already running
    logger.warning("cannot_generate_unified_signal_in_async_context")
    unified_signal = None
```

**Recommended**: **Option A** (make method async) - Cleanest and most future-proof

---

## 🟡 Missing Integration #2: EventBus Not Connected

### Location
- **File**: `src/polytrader/signals/polymarket/trade_planner.py`
- **Line**: 268

### The Gap
```python
# Line 268 - EventBus is None
self.signal_fusion_engine = SignalFusionEngine(
    registry=self.signal_registry,
    collector=self.signal_collector,
    database=self.database,
    event_bus=None,  # 🟡 Missing EventBus
)
```

### Why It Matters
- No monitoring events published
- SignalMonitor can't emit alerts
- Dashboard won't show unified signals
- Quality degradation alerts won't work

### The Fix
```python
# In TradePlanner.__init__ (add parameter)
def __init__(
    self,
    database: Optional[Database] = None,
    event_bus: Optional[EventBus] = None,  # ADD THIS
    use_new_framework: bool = True,
    enable_factor_analysis: bool = True,
    enable_hrp: bool = False,
    hrp_config: Optional[dict] = None,
    enable_unified_signals: bool = False,
    orderbook_analyzer=None,
):
    # Initialize EventBus if not provided
    if event_bus is None:
        from polytrader.orchestration.events import EventBus
        event_bus = EventBus()
    
    self.event_bus = event_bus
    
    # Pass to fusion engine
    self.signal_fusion_engine = SignalFusionEngine(
        registry=self.signal_registry,
        collector=self.signal_collector,
        database=self.database,
        event_bus=self.event_bus,  # PASS IT
    )

# In TradingOrchestrator (pass EventBus to TradePlanner)
self.trade_planner = TradePlanner(
    database=self.database,
    event_bus=self.event_bus,  # PASS IT
    enable_unified_signals=self.settings.use_unified_signals,
)
```

---

## 🟡 Missing Integration #3: RegimeDetector Not Initialized

### Location
- **File**: `src/polytrader/signals/polymarket/trade_planner.py`
- **Line**: 268

### The Gap
```python
self.signal_fusion_engine = SignalFusionEngine(
    registry=self.signal_registry,
    collector=self.signal_collector,
    database=self.database,
    regime_detector=None,  # 🟡 Missing RegimeDetector
    event_bus=None,
)
```

### Why It Matters
- Regime-aware weighting won't work
- Can't optimize weights per regime (trending vs mean-reverting)
- Missing adaptive feature

### The Fix
```python
# In TradePlanner.__init__
if enable_unified_signals:
    from polytrader.signals.polymarket.regime_detector import RegimeDetector
    
    self.regime_detector = RegimeDetector(database=self.database)
    
    self.signal_fusion_engine = SignalFusionEngine(
        registry=self.signal_registry,
        collector=self.signal_collector,
        database=self.database,
        regime_detector=self.regime_detector,  # ADD THIS
        event_bus=self.event_bus,
    )
```

---

## ⚠️ Verification Needed #4: MarketRepository.get_async()

### Location
- **File**: `src/polytrader/signals/polymarket/signal_collector.py`
- **Line**: 206

### The Question
```python
market = await market_repo.get_async(market_id)  # Does this method exist?
```

### Why It Matters
- If `get_async()` doesn't exist, signal collection will crash
- Need to verify or use sync method with thread executor

### How to Check
```python
# Check if method exists
from polytrader.data.storage import MarketRepository
import inspect

print(hasattr(MarketRepository, 'get_async'))
print([m for m in dir(MarketRepository) if 'async' in m.lower()])
```

### Possible Fix (if method doesn't exist)
```python
# Option 1: Use sync method in thread
market = await asyncio.to_thread(market_repo.get, market_id)

# Option 2: Make MarketRepository async-compatible
# (Requires more work)
```

---

## ⚠️ Verification Needed #5: IntelligenceAnalyzer._analyze_market()

### Location
- **File**: `src/polytrader/signals/polymarket/signal_collector.py`  
- **Line**: 373

### The Question
```python
intelligence = await self.intelligence_analyzer._analyze_market(market_id)
# Is _analyze_market() actually async?
```

### Why It Matters
- Code assumes it's async (uses `await`)
- But implementation in `data/intelligence/analyzer.py` line 165 might not match
- Will fail if method is sync

### How to Check
```bash
# Check if method is async
grep -A 5 "def _analyze_market" src/polytrader/data/intelligence/analyzer.py
# Look for "async def" vs "def"
```

### Possible Fix
```python
# If method is sync, use thread executor
intelligence = await asyncio.to_thread(
    self.intelligence_analyzer._analyze_market,
    market_id
)
```

---

## 📋 Complete Fix Checklist

### Must Fix Before Enabling

- [ ] 🔴 **Fix asyncio.run() bug** (trade_planner.py:607)
  - Make _plan_trades_new_framework async
  - Make plan_trades async
  - Update all callers to await
  
- [ ] 🟡 **Add EventBus to TradePlanner**
  - Add event_bus parameter
  - Initialize if not provided
  - Pass to SignalFusionEngine
  - Update TradingOrchestrator to pass EventBus

- [ ] 🟡 **Initialize RegimeDetector**
  - Import RegimeDetector
  - Create instance in TradePlanner
  - Pass to SignalFusionEngine

### Must Verify Before Enabling

- [ ] ⚠️ **Verify MarketRepository.get_async() exists**
  - Check repository code
  - Add async support if missing
  - Or use asyncio.to_thread() workaround

- [ ] ⚠️ **Verify IntelligenceAnalyzer._analyze_market() is async**
  - Check analyzer code
  - Handle sync method if needed
  - Update signal_collector if required

### Should Test Before Enabling

- [ ] Test signal collection from each source
  - Whale signals (FactorCalculator)
  - Insider signals (IntelligenceAnalyzer)
  - Orderbook signals (OrderbookAnalyzer)
  - Strategy signals (database query)
  - Momentum signals (SignalGenerator)
  - Intelligence signals (IntelligenceAnalyzer)

- [ ] Test end-to-end flow
  - Enable in test environment
  - Generate unified signal
  - Convert to AggregatedSignal
  - Pass through pipeline
  - Check for crashes

- [ ] Test API endpoints
  - Call GET /api/unified-signals/
  - Call GET /api/unified-signals/sources
  - Verify responses
  - Check database queries

---

## 🛠️ Recommended Fix Order

### Day 1: Critical Bugs

1. **Fix asyncio.run() bug** (2-3 hours)
   - Make methods async
   - Update callers
   - Test in async context

2. **Add EventBus integration** (1 hour)
   - Add parameter
   - Pass to fusion engine
   - Test event publishing

3. **Initialize RegimeDetector** (30 minutes)
   - Import and create
   - Pass to fusion engine

### Day 2: Verification & Testing

4. **Verify async methods** (2 hours)
   - Check MarketRepository.get_async()
   - Check IntelligenceAnalyzer._analyze_market()
   - Fix incompatibilities

5. **Test signal collection** (2-3 hours)
   - Test each collection method
   - Verify with real data
   - Handle errors gracefully

6. **End-to-end test** (2 hours)
   - Enable in test env
   - Generate signals
   - Check for crashes
   - Validate output

### Day 3: Validation

7. **Performance testing** (2 hours)
   - Measure latency
   - Test with 100 markets
   - Validate targets met

8. **API testing** (1 hour)
   - Test all endpoints
   - Verify responses
   - Check database queries

**Total**: ~3 days of focused work to make production-ready

---

## 🎯 Current Status vs Required Status

### Current

| Aspect | Status | Grade |
|--------|--------|-------|
| Code Quality | Good | ⭐⭐⭐⭐ |
| Integration | Broken | ⭐⭐ |
| Testing | None | ⭐ |
| Production Ready | No | 🔴 |

### Required for Enable

| Aspect | Required | Timeline |
|--------|----------|----------|
| Code Quality | No critical bugs | 1 day |
| Integration | Fully connected | 1 day |
| Testing | End-to-end passes | 1-2 days |
| Production Ready | Safe to enable | 3-5 days |

---

## 📝 Action Plan

### Phase 1: Fix Bugs (1 day)
- Fix asyncio.run() bug
- Add EventBus integration
- Initialize RegimeDetector
- Verify async methods

### Phase 2: Test (1-2 days)
- Test signal collection
- End-to-end integration test
- API endpoint testing
- Performance validation

### Phase 3: Validate (2-3 days)
- Paper trading test
- Monitor for 48 hours
- Collect performance data
- Validate improvements

**Total**: 4-6 days to production-ready

---

## ✅ What to Do Right Now

### Immediate Actions

1. **DO NOT ENABLE** - Keep `USE_UNIFIED_SIGNALS=false`
2. **Create fix branch** - `git checkout -b fix/unified-signals-bugs`
3. **Fix asyncio.run() bug** - See Option A above
4. **Test locally** - Verify no crashes
5. **Create PR** - Get review before deploying fixes

### This Week

- Fix all critical bugs
- Verify all integrations
- Test end-to-end
- Update documentation

### Next Week

- Deploy fixes
- Enable in test environment
- Monitor for issues
- Collect data

---

**Status**: 🔴 **BUGS IDENTIFIED**  
**Next Action**: FIX CRITICAL BUGS  
**Timeline**: 1 day to fix, 3-5 days to validate  
**Priority**: HIGH (but feature flag protects production)
