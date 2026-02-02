# Audit Findings: Circular Dependencies and Import Issues

**Category:** Cross-Component Integration
**Severity:** P2-P3 LOW-MEDIUM
**Date:** 2026-02-02

---

## Executive Summary

The codebase uses several patterns to handle circular dependencies:
1. `TYPE_CHECKING` imports (33 files)
2. Lazy imports inside functions
3. `__getattr__` lazy loading

Most are handled correctly, but some patterns create maintenance burden and potential runtime risks.

---

## Issue 1: TYPE_CHECKING Exports (Potential Runtime Failure)

**File:** `src/polytrader/execution/polymarket/__init__.py`
**Severity:** P2 - May cause import errors
**Risk:** Runtime import failures

### Problem

All exports in this module are inside `TYPE_CHECKING`, meaning they're only available for type hints, not runtime imports.

### Code Pattern

```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
    from polytrader.execution.polymarket.smart_router import SmartOrderRouter
    # ... more imports ...

__all__ = [
    "PolymarketExecutionService",
    "SmartOrderRouter",
    # ... listed but not actually importable at runtime
]
```

### Risk

```python
# This will FAIL at runtime
from polytrader.execution.polymarket import PolymarketExecutionService

# Error: cannot import name 'PolymarketExecutionService' from 'polytrader.execution.polymarket'
```

### Recommended Fix

If these should be importable at runtime, move outside TYPE_CHECKING:

```python
# Make available at runtime
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.execution.polymarket.smart_router import SmartOrderRouter

__all__ = [
    "PolymarketExecutionService",
    "SmartOrderRouter",
]
```

Or if circular dependency is the issue, use lazy loading with `__getattr__`.

---

## Issue 2: Documented Circular Dependency Chain

**File:** `src/polytrader/core/circuit_breaker.py`
**Severity:** P3 - Documented and handled
**Lines:** 47-49

### Pattern

```python
# Lazy import to break circular dependency:
# circuit_breaker -> observability.metrics -> observability.alerts -> storage.models -> storage.database -> circuit_breaker
from polytrader.observability.metrics import get_counter, get_gauge
```

### Status

This is properly documented and handled via lazy import. No action needed, but worth noting the dependency chain.

---

## Issue 3: Heavy Lazy Import Usage in Key Files

**Severity:** P3 - Maintenance burden

### Files with Many Lazy Imports

| File | Lazy Import Count | Risk |
|------|-------------------|------|
| `orchestration/trading_loop.py` | 10+ | High complexity |
| `signals/polymarket/trade_planner.py` | 15+ | High complexity |
| `signals/polymarket/signal_to_order.py` | 8+ | Medium complexity |

### Example from `trade_planner.py`

```python
def __init__(self, ...):
    # Lines 89-90
    from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
    
    # Lines 142-146
    from polytrader.portfolio.hrp_engine import HRPEngine
    from polytrader.portfolio.optimizer_service import PortfolioOptimizerService
    from polytrader.portfolio.rebalancing_manager import RebalancingManager
    from polytrader.portfolio.category_diversification import CategoryDiversificationFilter
    
    # Lines 209-344 - Multiple strategy imports inside __init__
```

### Risk

- Deferred import errors (fail on first use, not at startup)
- Harder to understand dependencies
- Performance overhead (import on every instantiation if not cached)

### Recommendation

Consider extracting shared types to a common module to reduce circular dependencies at the source.

---

## Issue 4: `__getattr__` Lazy Loading

**File:** `src/polytrader/risk/polymarket/__init__.py`
**Severity:** P3 - Appropriate pattern, but document

### Pattern

```python
def __getattr__(name: str):
    """Lazy load to avoid circular imports and startup issues."""
    if name == "TailRiskCalculator":
        from polytrader.risk.polymarket.tail_risk import TailRiskCalculator
        return TailRiskCalculator
    if name == "PolymarketRiskManager":
        from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
        return PolymarketRiskManager
    if name == "RiskDashboard":
        from polytrader.risk.polymarket.risk_dashboard import RiskDashboard
        return RiskDashboard
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
```

### Reasons Documented

- `TailRiskCalculator`, `TailRiskMetrics` - Avoid numpy segmentation fault
- `PolymarketRiskManager` - Avoid SQLAlchemy model loading issues
- `RiskDashboard` - Avoid circular import with orchestration

### Status

Appropriately handled. The `__getattr__` pattern is the recommended way to handle this.

---

## Issue 5: Bidirectional Dependencies

**Severity:** P3 - Architectural consideration

### Signals ↔ Risk Coupling

```
signals/strategy_performance.py ←── risk/kelly/engine.py
         │                              │
         └──────── imports ─────────────┘
```

**Files involved:**
- `src/polytrader/risk/polymarket/kelly/engine.py` imports `StrategyPerformanceTracker`
- `src/polytrader/risk/polymarket/enhanced_edge_calculator.py` imports `StrategyPerformance`

**Status:** Documented in `docs/MODULE_BOUNDARIES.md` as allowed dependency.

### Orchestration ↔ Execution Coupling

```
orchestration/trading_loop.py ──→ execution/polymarket/execution_service.py (lazy)
                                          │
execution/polymarket/resolution_monitor.py ──→ orchestration/outcome_tracker.py
```

**Status:** Handled via lazy imports.

---

## Issue 6: Duplicate Import (Minor)

**File:** `src/polytrader/signals/polymarket/integrated_strategy_evaluator.py`
**Severity:** P3 - Minor cleanup
**Line:** 30

### Problem

Duplicate `Optional` import from typing.

### Code

```python
from typing import Optional, TYPE_CHECKING
# ... later ...
from typing import Optional  # Duplicate
```

### Fix

Remove the duplicate import line.

---

## TYPE_CHECKING Usage Summary

**Total Files Using TYPE_CHECKING:** 33

### Key Files

| File | Imports Protected |
|------|-------------------|
| `orchestration/trading_loop.py` | `PolymarketExecutionService`, `IntelligenceOrchestrator` |
| `risk/polymarket/unified_risk_validator.py` | `PolymarketRiskManager`, `RiskEnforcer` |
| `risk/polymarket/kelly/engine.py` | `PolymarketRiskManager` |
| `signals/polymarket/signal_to_order.py` | Execution and risk services |
| `signals/polymarket/signal_aggregator.py` | `OrderbookSignals` |
| `signals/polymarket/integrated_strategy_evaluator.py` | Kelly components |

---

## Recommended Actions

### High Priority
- [ ] Verify `execution/polymarket/__init__.py` exports work at runtime
- [ ] Add import smoke tests for all `__init__.py` modules

### Medium Priority
- [ ] Consider extracting `StrategyPerformance` to shared module
- [ ] Document lazy import patterns with comments
- [ ] Remove duplicate import in `integrated_strategy_evaluator.py`

### Low Priority
- [ ] Review if all TYPE_CHECKING imports are necessary
- [ ] Monitor for new circular dependencies as code evolves
- [ ] Consider dependency injection for complex circular dependencies

---

## Verification Commands

```bash
# Find TYPE_CHECKING imports
grep -rn "if TYPE_CHECKING" src/polytrader/ | wc -l

# Find lazy imports in functions
grep -rn "from polytrader" src/polytrader/ | grep "def " -B5 | head -50

# Find __getattr__ patterns
grep -rn "__getattr__" src/polytrader/

# Test runtime imports
python -c "from polytrader.execution.polymarket import PolymarketExecutionService"
python -c "from polytrader.risk.polymarket import PolymarketRiskManager"
```

---

## Architectural Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                        Module Dependencies                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   ┌──────────┐       TYPE_CHECKING        ┌───────────────┐    │
│   │ signals  │ ◄─────────────────────────► │     risk      │    │
│   │          │                            │               │    │
│   │ strategy │ ◄─── runtime import ─────── │ kelly/engine  │    │
│   │ perf     │                            │               │    │
│   └──────────┘                            └───────────────┘    │
│        │                                         │              │
│        │ TYPE_CHECKING                           │ lazy         │
│        ▼                                         ▼              │
│   ┌──────────────┐                        ┌───────────────┐    │
│   │ orchestration │ ◄─── lazy import ────► │  execution    │    │
│   │ trading_loop  │                        │  service      │    │
│   └──────────────┘                        └───────────────┘    │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```
