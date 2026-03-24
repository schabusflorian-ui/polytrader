# Code Organization Audit

This document reviews the current code structure, identifies issues, and proposes improvements.

## Current Structure

```
src/polytrader/
├── core/                    # Core domain (10 files)
│   ├── models.py           # Domain models
│   ├── models_polymarket.py # Polymarket models
│   ├── types.py            # Type definitions
│   ├── exceptions.py       # Exception hierarchy
│   ├── config.py           # Configuration (563 lines)
│   ├── logging.py          # Logging setup
│   └── retry.py            # Retry logic
├── data/                    # Data layer (20 files)
│   ├── ingestion/          # Ingestion services
│   ├── polymarket/         # API clients
│   └── storage/            # Database
│       ├── database.py     # Connection management
│       ├── models.py       # ORM models
│       └── repositories.py  # Repositories (1257 lines) ⚠️
├── signals/                 # Signals layer (25 files)
│   └── polymarket/
│       ├── signal_engine.py
│       ├── signal_to_order.py (686 lines) ⚠️
│       └── strategies/
├── risk/                    # Risk layer (20 files)
│   └── polymarket/
│       └── kelly/
│           └── engine.py (633 lines) ⚠️
├── execution/               # Execution layer (5 files)
├── backtest/                # Backtesting (10 files)
│   └── engine.py (759 lines) ⚠️
├── api/                     # API layer (10 files)
└── observability/          # Observability (5 files)
```

## Issues Identified

### 1. Large Files (>500 lines)

| File | Lines | Issue | Recommendation |
|------|-------|-------|---------------|
| `repositories.py` | 1257 | Too many responsibilities | Split by domain |
| `kelly/engine.py` | 633 | Complex orchestrator | Extract sub-components |
| `signal_to_order.py` | 686 | Multiple concerns | Split conversion logic |
| `backtest/engine.py` | 759 | Complex engine | Separate simulation from orchestration |
| `config.py` | 563 | Many settings | Group related settings |

### 2. Code Organization Issues

#### Issue: `repositories.py` is Too Large

**Current**: Single file with all repositories (1257 lines)

**Problem**:
- Hard to navigate
- Merge conflicts
- Difficult to test individual repositories
- Violates Single Responsibility Principle

**Solution**: Split by domain
```
data/storage/repositories/
├── __init__.py
├── market_repository.py
├── outcome_repository.py
├── order_repository.py
├── trade_repository.py
├── position_repository.py
├── signal_repository.py
├── ohlcv_repository.py
├── orderbook_repository.py
└── strategy_repository.py
```

#### Issue: `kelly/engine.py` is Complex

**Current**: Single file orchestrating all Kelly components (633 lines)

**Problem**:
- Too many responsibilities
- Hard to test individual components
- Difficult to understand flow

**Solution**: Keep engine as orchestrator, extract complex logic
```
risk/polymarket/kelly/
├── engine.py (orchestrator, ~200 lines)
├── portfolio_optimizer.py (extracted)
├── correlation_handler.py (extracted)
└── ... (other components already separated)
```

#### Issue: `signal_to_order.py` Mixes Concerns

**Current**: Signal conversion, order creation, validation (686 lines)

**Problem**:
- Multiple responsibilities
- Hard to test
- Difficult to modify

**Solution**: Split into focused modules
```
signals/polymarket/
├── signal_to_order.py (conversion only, ~200 lines)
├── order_builder.py (order creation)
└── order_validator.py (validation)
```

#### Issue: `backtest/engine.py` is Monolithic

**Current**: Engine, simulation, reporting (759 lines)

**Problem**:
- Too many responsibilities
- Hard to test
- Difficult to extend

**Solution**: Separate concerns
```
backtest/
├── engine.py (orchestration, ~200 lines)
├── simulator.py (already exists, enhance)
├── reporter.py (already exists, enhance)
└── executor.py (execution logic)
```

### 3. Module Coupling

#### Tight Coupling

1. **TradePlanner → Multiple Layers**
   - **Status**: Acceptable (orchestrator pattern)
   - **Action**: Keep as is

2. **SignalEngine → Database**
   - **Status**: Acceptable (uses repositories)
   - **Action**: No change needed

#### Loose Coupling (Good)

1. **API Clients → Core**: Only depends on core ✅
2. **Repositories → Core**: Only depends on core models ✅
3. **Strategies → Base Strategy**: Depend on abstraction ✅

### 4. Code Duplication

#### Duplicate Patterns

1. **Repository Pattern**: Repeated across repositories
   - **Status**: Acceptable (pattern, not duplication)
   - **Action**: Consider base repository class if needed

2. **Retry Logic**: Used in multiple API clients
   - **Status**: Good (shared via decorator)
   - **Action**: No change needed

3. **Error Handling**: Similar patterns across modules
   - **Status**: Good (shared exception hierarchy)
   - **Action**: Document patterns (see ERROR_HANDLING.md)

### 5. Missing Abstractions

#### Missing Interfaces

1. **Repository Interface**: No base repository class
   - **Impact**: Low (repositories are similar but not identical)
   - **Action**: Consider if adding more repositories

2. **Strategy Interface**: Already has `BaseStrategy` ✅
3. **Data Source Interface**: Missing (for alternative data)
   - **Impact**: Medium (Alternative Data agent will address)
   - **Action**: Wait for Alternative Data agent

## Refactoring Plan

### Phase 1: High Priority (Week 1)

#### 1.1 Split `repositories.py`

**Priority**: High
**Effort**: Medium
**Impact**: High (improves maintainability)

**Steps**:
1. Create `data/storage/repositories/` directory
2. Split each repository into separate file
3. Update imports across codebase
4. Run tests to ensure no breakage

**Files to Create**:
- `market_repository.py`
- `outcome_repository.py`
- `order_repository.py`
- `trade_repository.py`
- `position_repository.py`
- `signal_repository.py`
- `ohlcv_repository.py`
- `orderbook_repository.py`
- `strategy_repository.py` (if exists)

#### 1.2 Extract from `kelly/engine.py`

**Priority**: High
**Effort**: Low
**Impact**: Medium (improves testability)

**Steps**:
1. Review engine.py to identify extractable logic
2. Move complex calculations to separate modules
3. Keep engine as orchestrator
4. Update tests

### Phase 2: Medium Priority (Week 2)

#### 2.1 Split `signal_to_order.py`

**Priority**: Medium
**Effort**: Medium
**Impact**: Medium

**Steps**:
1. Extract order building logic
2. Extract validation logic
3. Keep conversion logic in main file
4. Update imports

#### 2.2 Split `backtest/engine.py`

**Priority**: Medium
**Effort**: Medium
**Impact**: Medium

**Steps**:
1. Extract execution logic
2. Keep orchestration in engine
3. Enhance existing simulator/reporter
4. Update tests

### Phase 3: Low Priority (Future)

#### 3.1 Group `config.py` Settings

**Priority**: Low
**Effort**: Low
**Impact**: Low (improves readability)

**Options**:
- Keep as is (works fine)
- Split into domain-specific config classes
- Use Pydantic model composition

## File Size Guidelines

| Type | Target | Current Max | Status |
|------|--------|------------|--------|
| **Repository** | <300 lines | 1257 | ⚠️ Needs splitting |
| **Service** | <400 lines | 633 | ⚠️ Some need refactoring |
| **Engine** | <500 lines | 759 | ⚠️ Needs splitting |
| **Model** | <200 lines | ~150 | ✅ OK |
| **Client** | <300 lines | ~300 | ✅ OK |
| **Strategy** | <300 lines | ~200 | ✅ OK |

## Code Quality Metrics

### Complexity

| Metric | Target | Current | Status |
|--------|--------|---------|--------|
| **Cyclomatic Complexity** | <10 | Unknown | ⚠️ Need analysis |
| **Function Length** | <50 lines | Unknown | ⚠️ Need analysis |
| **Class Length** | <500 lines | 1257 | ⚠️ Some exceed |
| **File Length** | <1000 lines | 1257 | ⚠️ Some exceed |

### Coupling

| Metric | Target | Current | Status |
|--------|--------|---------|--------|
| **Afferent Coupling** | <10 | Unknown | ⚠️ Need analysis |
| **Efferent Coupling** | <10 | Unknown | ⚠️ Need analysis |
| **Circular Dependencies** | 0 | 0 | ✅ Good |

## Recommendations

### Immediate Actions

1. **Split `repositories.py`** (High priority)
   - Biggest impact on maintainability
   - Relatively straightforward
   - Low risk

2. **Extract from `kelly/engine.py`** (High priority)
   - Improves testability
   - Low risk
   - Medium effort

### Future Improvements

3. **Split `signal_to_order.py`** (Medium priority)
   - Improves organization
   - Medium effort
   - Low risk

4. **Split `backtest/engine.py`** (Medium priority)
   - Improves organization
   - Medium effort
   - Low risk

5. **Code Complexity Analysis** (Low priority)
   - Use tools (radon, pylint) to measure complexity
   - Identify complex functions
   - Refactor as needed

## Tools for Analysis

### Recommended Tools

1. **radon**: Code complexity analysis
   ```bash
   pip install radon
   radon cc src/polytrader --min B
   ```

2. **pylint**: Code quality analysis
   ```bash
   pip install pylint
   pylint src/polytrader
   ```

3. **vulture**: Find dead code
   ```bash
   pip install vulture
   vulture src/polytrader
   ```

4. **pydeps**: Dependency graph
   ```bash
   pip install pydeps
   pydeps src/polytrader
   ```

## Success Criteria

- [ ] All files <1000 lines
- [ ] All classes <500 lines
- [ ] All functions <50 lines
- [ ] Cyclomatic complexity <10 per function
- [ ] No circular dependencies
- [ ] Clear module boundaries
- [ ] Easy to navigate codebase

---

*Last updated: 2025-01-16*
