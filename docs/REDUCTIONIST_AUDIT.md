# Polytrader Reductionist Audit (v2 — Corrected)

**Date:** 2026-02-28
**Purpose:** Identify genuine complexity problems vs. intentional architecture. Propose targeted simplifications.

---

## Corrections from v1

The initial audit (v1) superficially labelled several systems as "duplicates" or "dormant" without understanding their distinct purposes. Deep-dive investigation revealed:

1. **Whale/smart-money files are NOT duplicates** — they form a deliberate pipeline (detection → profiling → signal conversion → alerting), each at a different layer
2. **6 regime detectors are NOT the same problem** — they answer fundamentally different questions (market regime vs. portfolio state vs. resolution dynamics vs. transition probabilities)
3. **"Dormant" modules are mostly active** — biases/ is used by TradePlanner, context/ provides market-level analysis, optimization/ feeds the autonomous learning loop, revenue/ is used by market-making strategies
4. **Orchestration components are mostly running** — feedback_controller, autonomous_system, and recalibration_orchestrator ARE instantiated and scheduled (just dormant until enough trade history accumulates)
5. **data/metrics/ vs risk/ are NOT the same** — metrics/ computes market fundamentals ("what is this market like?"), risk/ manages position sizing ("how much should we risk?")
6. **monitoring/ vs observability/ are complementary** — monitoring = alerts/SLOs, observability = metrics/tracing

**What v1 got right:** Strategy duplicates (base+enhanced), some orchestration bloat (leader_election, event bus without handlers), and the need to simplify the trading loop init.

---

## What's Actually Well-Designed (Preserve)

### Whale/Smart Money Pipeline
A deliberate 4-layer architecture, each file serving a distinct role:

```
Raw blockchain data
    ↓
[DETECTION]
├─ fresh_wallet_detector.py    → Flag new wallets making large bets
├─ wallet_cluster_detector.py  → Identify coordinated multi-wallet entities
├─ enhanced_insider_detector.py → Multi-factor insider scoring (aggregates 4 detectors)
└─ whale_monitor.py            → Real-time top-100 whale position tracking
    ↓
[PROFILING & VALIDATION]
├─ whale_tracker.py            → Historical performance profiling (win rate, Sharpe)
├─ whale_alignment_calculator.py → Correlation analysis (do our signals agree with whales?)
└─ token_resolver.py           → ID → human-readable market mapping (utility)
    ↓
[SIGNAL GENERATION]
├─ smart_money_signals.py      → Convert whale consensus → BUY/SELL signals
└─ fresh_wallet_signal_converter.py → Convert fresh wallet alerts → insider_trading_signals
    ↓
[ALERTING]
└─ fresh_wallet_alerter.py     → Real-time WebSocket broadcast of suspicious activity
```

**Verdict:** Each file has unique input/output and purpose. No consolidation needed.

### Regime Detection — 5 Distinct Concerns

| Component | Question Answered | Level | Methodology |
|-----------|------------------|-------|-------------|
| signals/regime_detector.py | "Is the market trending, mean-reverting, or volatile?" | Market | Heuristic rules on price/volume (22 consumers) |
| analytics/regime/markov_regime_model.py | "What are transition probabilities? What comes next?" | Market | Hidden Markov Model with expected duration |
| analytics/regime/portfolio_state_machine.py | "What lifecycle state is this position in?" | Position | Deterministic state machine (NOT a regime detector) |
| analytics/regime/resolution_path_model.py | "How likely is this market to resolve YES/NO? When?" | Market (prediction-specific) | Absorbing Markov chain on price levels |
| analytics/regime/integration.py | "Should I enter? At what size? When exit?" | Workflow | Orchestrates resolution_path + portfolio_state_machine |
| backtest/regime_detector.py | "What was the historical regime?" (for backtesting) | Market (historical) | ADX + Hurst exponent |

**Verdict:** These are NOT duplicates. portfolio_state_machine and resolution_path_model are prediction-market-specific innovations. Only signals/regime_detector and backtest/regime_detector have potential overlap (both classify market regime, different indicators).

### Active "Dormant" Modules

| Module | Actual Status | Used By |
|--------|--------------|---------|
| analytics/biases/ | **ACTIVE-PRODUCTION** | TradePlanner, StrategyContext, BiasExploitationStrategy |
| analytics/context/ | **ACTIVE-PRODUCTION** | Strategy routing, integration tests |
| optimization/ | **ACTIVE-SUPPORTING** | FeedbackController, RecalibrationOrchestrator |
| revenue/ | **ACTIVE-STRATEGIC** | LiquidityFarmingStrategy, OrderflowStrategy, SpreadCaptureStrategy |
| ml/features.py | **ACTIVE-SUPPORTING** | Value strategies, resolution monitoring |
| analytics/options_analogs/ | **ACTIVE-SUPPORTING** | TalebStyleTailRiskStrategy |
| data/metrics/ | **ACTIVE-SUPPORTING** | Market fundamentals (distinct domain from risk/) |
| monitoring/ | **ACTIVE-PRODUCTION** | Alert delivery, SLO tracking |
| observability/ | **ACTIVE-PRODUCTION** | Metrics collection, tracing |

### Orchestration — More Active Than Expected

| Component | Status | Notes |
|-----------|--------|-------|
| lifecycle.py | **CRITICAL** | Manages startup/shutdown callbacks, essential for graceful restart |
| recalibration_orchestrator.py | **ACTIVE** | Scheduled hourly/daily/weekly. Recalibrates factor weights based on IC drift |
| autonomous_system.py | **ACTIVE (Phase 1)** | Started in trading_loop. Creates ranking_loop + feedback_controller. Dormant until trade history. |
| automated_ranking_loop.py | **ACTIVE** | Runs via autonomous_system, re-ranks agents daily |
| feedback_controller.py | **ACTIVE (dormant)** | Created, started, waiting for trade snapshots to act on |

---

## Genuine Problems (What Should Change)

After correcting the false positives, the real issues are narrower but still impactful:

### Problem 1: Trading Loop Init Complexity (High Impact)

**trading_loop.py** is 1,195 lines. The core loop is ~200 lines. The rest is initialization (340 lines), scheduler configuration (206 lines as procedural code), and deprecated methods.

**What's wrong:**
- 25+ services initialized in `__init__`, each with its own try/catch and fallback logic
- Circular dependency workaround (lines 161-194): ArbitrageHandler and RealtimeArbitrageDetector wire each other
- Scheduler setup is 206 lines of repetitive `self.scheduler.add_periodic_task(...)` calls
- 3 deprecated wrapper methods (lines 892-924) that just delegate
- When debugging a trading issue, you spend more time reading init than trading logic

**Proposed fix:** Extract init to a factory. Convert scheduler config to a declarative list. Remove deprecated methods.

```python
# Before: 206 lines of procedural scheduler config
self.scheduler.add_periodic_task("market_discovery", self._discover_markets, minutes=15)
self.scheduler.add_periodic_task("signal_generation", self._generate_signals, minutes=5)
# ... 18 more identical patterns

# After: 20 lines declarative
SCHEDULED_TASKS = [
    ("market_discovery", "_discover_markets", {"minutes": 15}),
    ("signal_generation", "_generate_signals", {"minutes": 5}),
    # ...
]
for name, method, kwargs in SCHEDULED_TASKS:
    self.scheduler.add_periodic_task(name, getattr(self, method), **kwargs)
```

**Impact:** trading_loop.py drops from 1,195 → ~600 lines. Debugging becomes reading the loop, not the init.

### Problem 2: Strategy Duplicates (Medium Impact)

These are genuine duplicates where enhanced versions supersede originals but both remain registered:

| Original | Enhanced | Evidence |
|----------|----------|----------|
| ContrarianStrategy | ContrarianStrategyEnhanced | Enhanced adds dynamic thresholds + ADX filter. Static thresholds are strict subset. |
| SentimentMeanReversionStrategy | SentimentMeanReversionEnhanced | Enhanced adds multi-timeframe + dynamic band width. Base is subset. |
| WhaleFollowingStrategy | EnhancedWhaleFollowingStrategy | Enhanced adds quality scoring + adaptive sizing. Base is subset. |

**Also genuinely problematic:**
- TailRiskOptionalityStrategy registered twice under different names (same class, "conservative" variant)
- 3 tail risk variants in tail_risk_variants.py that may have concluded their experimentation
- 8 strategies defined but never registered — dead code that confuses new agents

**Proposed fix:** For each pair, make enhanced the default. Remove base registration (keep code for reference but don't register). For unregistered strategies: mark with `# UNREGISTERED: [reason]` comment.

**Impact:** ~3 fewer active strategies in signal fusion, cleaner registration.

### Problem 3: EventBus Without Handlers (Low-Medium Impact)

EventBus (events.py, 199 lines) is instantiated, events are published by 15+ files, but **no handlers are registered to consume events**. It's infrastructure for a pub/sub pattern that was never completed.

**What's happening:** Events like `SYSTEM_STARTED`, `RISK_DASHBOARD_UPDATE`, `OPPORTUNITY_DETECTED` are published and silently discarded. This is wasted CPU and misleading — it looks like event-driven architecture but isn't.

**Proposed fix:** Two options:
1. **Complete it:** Register actual handlers (route events to Slack alerts, metrics, etc.)
2. **Remove the publishes:** Strip the 15+ `event_bus.publish()` calls and the EventBus class

**Recommendation:** Option 2. If you need pub/sub later, build it with actual subscribers from day one. Current state is worse than no event bus — it suggests capabilities that don't exist.

### Problem 4: Leader Election on Single-Instance Railway (Low Impact)

leader_election.py (585 lines) implements distributed leader election via Redis. Railway enforces `numReplicas=1`. This code is never imported in production.

**Proposed fix:** Don't delete — move to `src/polytrader/infrastructure/ha/` or similar. It may be useful if deployment model changes. But it shouldn't be in the orchestration package where it confuses agents auditing the trading loop.

### Problem 5: HeartbeatManager Never Beats (Low Impact)

health.py's HeartbeatManager is instantiated in trading_loop.py but `beat()` is never called. The health check infrastructure exists but doesn't pulse. Railway uses HTTP health checks (on the API service), so file-based heartbeat is irrelevant for the trading loop service.

**Proposed fix:** Either call `beat()` in the main loop (if you want file-based health for non-HTTP services on Railway) or remove the instantiation.

### Problem 6: Recalibration Orchestrator Internal Structure (Medium Impact)

recalibration_orchestrator.py (1,664 lines) is the largest single class in orchestration. While it IS actively running (hourly/daily/weekly), its internal structure is hard to work with:
- 174-line FACTOR_REGISTRY dict could be loaded from config
- 162-line RecalibrationConfig dataclass has 50+ parameters
- 988-line monolithic class mixes IC monitoring, weight optimization, factor retirement, and event recording

**Proposed fix:** Extract FACTOR_REGISTRY to a YAML/JSON config file. Split the class into focused components (ICMonitor, WeightOptimizer, FactorRetirer) coordinated by a slim orchestrator. Don't change behavior, just structure.

### Problem 7: Regime Detector Overlap (Low Impact, Specific)

Only ONE genuine overlap exists: `signals/polymarket/regime_detector.py` (market regime from price/volume) and `backtest/regime_detector.py` (market regime from OHLCV+ADX+Hurst). Both classify market regime but with different indicators and for different contexts (live vs. historical).

**Proposed fix:** Not urgent. If consolidating, extract shared interface. Keep separate implementations for live (fast, streaming) vs. backtest (full OHLCV available).

---

## Revised Cleanup Plan

### Phase R1: No-Risk Quick Wins

| # | Action | Impact | Lines |
|---|--------|--------|-------|
| R1.1 | Remove 3 deprecated methods in trading_loop.py | Cleaner code | ~100 |
| R1.2 | Remove event_bus.publish() calls (15+ locations) OR wire actual handlers | Stop misleading pub/sub facade | ~50-199 |
| R1.3 | Move leader_election.py to infrastructure/ha/ | Declutter orchestration | 0 (move) |
| R1.4 | Fix heartbeat: either call beat() or remove instantiation | Consistent behavior | ~5 |
| R1.5 | Mark unregistered strategies with `# UNREGISTERED: [reason]` | Documentation | 0 |
| R1.6 | Remove duplicate strategy registrations (keep enhanced, deregister base) | Cleaner signal fusion | ~50 |

### Phase R2: Structural Improvements

| # | Action | Impact | Lines Saved |
|---|--------|--------|-------------|
| R2.1 | Extract trading_loop.py init to OrchestratorFactory | Readable trading loop | ~400 |
| R2.2 | Convert scheduler setup to declarative task list | Readable configuration | ~150 |
| R2.3 | Split recalibration_orchestrator into focused components | Testable, debuggable | ~0 (restructure) |
| R2.4 | Extract FACTOR_REGISTRY from recalibration_orchestrator to config file | Configurable without code change | ~174 |
| R2.5 | Consolidate tail risk variants (if experimentation concluded) | Fewer moving parts | ~500 |

### Phase R3: Deeper Cleanup (Requires Investigation)

These require understanding current state before acting:

| # | Question to Answer First | Action If Yes | Action If No |
|---|-------------------------|---------------|--------------|
| R3.1 | Is the EventBus planned to get handlers? | Wire handlers | Remove EventBus class entirely |
| R3.2 | Is tail risk variant experimentation complete? | Consolidate to 1 class + TalebStyle | Keep variants, document purpose |
| R3.3 | Are both whale Railway services needed? | Keep both | Merge into single service |
| R3.4 | Could signals/regime_detector and backtest/regime_detector share an interface? | Extract shared interface | Leave separate |
| R3.5 | Are the 8 unregistered strategies planned for future use? | Register or mark experimental | Delete (git has history) |

---

## What We're NOT Doing (And Why — Corrected)

| v1 Proposal | Why We're NOT Doing It |
|-------------|----------------------|
| Delete analytics/biases/ | **WRONG.** Actively used by TradePlanner and StrategyContext. Core competitive advantage. |
| Delete analytics/context/ | **WRONG.** Active in strategy routing and integration tests. Distinct from StrategyContext. |
| Delete optimization/ | **WRONG.** Used by FeedbackController and RecalibrationOrchestrator. Part of learning loop. |
| Delete revenue/ | **WRONG.** Used by LiquidityFarming, Orderflow, SpreadCapture strategies. Strategic for market-making. |
| Delete data/metrics/ | **WRONG.** Different domain from risk/. Computes market fundamentals, not position risk. |
| Consolidate 6 regime detectors to 1 | **WRONG.** They answer different questions at different levels (market/position/resolution). |
| Consolidate whale systems to 1 | **WRONG.** They form a deliberate pipeline (detection → profiling → signals → alerts). |
| Delete feedback_controller | **WRONG.** Instantiated and started via autonomous_system. Dormant until trade history accumulates. |
| Merge monitoring/ + observability/ | **WRONG.** Complementary: monitoring = alerts/SLOs, observability = metrics/tracing. |
| Delete lifecycle.py | **WRONG.** Critical for startup/shutdown callbacks. Not optional. |
| Delete autonomous_system.py | **WRONG.** Running in Phase 1 (monitoring). Designed for gradual activation. |

---

## Anti-Patterns Still Valid (From v1)

### 1. "Enhanced" Strategy Pattern
**Symptom:** StrategyX and StrategyXEnhanced both registered.
**Rule:** When enhancing, REPLACE the original registration. Keep code if needed for reference.

### 2. "Never Delete" Pattern
**Symptom:** Deprecated methods in trading_loop.py. Unregistered strategy classes.
**Rule:** Remove deprecated code. Git has history.

### 3. "Init Sprawl" Pattern
**Symptom:** 340-line `__init__` with 25+ service initializations, each wrapped in try/catch.
**Rule:** Use a factory or builder pattern. Keep `__init__` to assignment, move construction elsewhere.

### 4. "Procedural Config" Pattern
**Symptom:** 206 lines of `scheduler.add_periodic_task()` calls.
**Rule:** Declarative config. List of tuples or YAML, not procedural code.

### 5. "Facade Without Substance" Pattern
**Symptom:** EventBus publishes events nobody subscribes to.
**Rule:** Don't build pub/sub infrastructure without subscribers. Either wire handlers or don't publish.

---

## Summary

### v1 proposed removing ~28,550 lines across 61 files.
### v2 proposes ~1,000 lines of actual removal + structural improvements.

The difference is understanding: most of what looked like bloat is actually a well-designed system with deliberate separation of concerns. The real problems are:

1. **Trading loop readability** — init sprawl and procedural config (fixable with patterns)
2. **3 strategy duplicate pairs** — enhanced superseded base but both registered (fixable immediately)
3. **EventBus facade** — infrastructure without implementation (decide: complete or remove)
4. **Recalibration orchestrator structure** — working but monolithic (refactor internally)
5. **Leader election + heartbeat** — misplaced/unused on Railway (move/fix)

The codebase is ~95% intentional. The 5% that's problematic is concentrated in the orchestration layer's internal structure, not in missing or duplicate modules.
