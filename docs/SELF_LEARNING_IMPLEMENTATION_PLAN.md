# Self-Learning System Implementation Plan

## Executive Summary

This plan transforms Polytrader's learning infrastructure from isolated components into a unified feedback loop. The focus is on **connecting existing functional code** rather than building new sophistication.

**Current State**: Infrastructure exists but operates in silos
**Target State**: Unified learning loop where outcomes inform future decisions

---

## Infrastructure Audit Summary

| Component | Status | Location | Action Needed |
|-----------|--------|----------|---------------|
| Signal Decay Tracker | ✅ FUNCTIONAL, ❌ UNUSED | `backtest/signal_decay_tracker.py` | Wire to factor reweighting |
| Capacity Analyzer | ✅ FUNCTIONAL, ❌ UNUSED | `backtest/capacity_analyzer.py` | Wire to position sizing |
| Slippage Tracker | ✅ INTEGRATED | `execution/polymarket/slippage_tracker.py` | Already working |
| PCA Factor Discovery | ✅ FUNCTIONAL, ⚠️ PARTIAL | `optimization/pca_factor_discovery.py` | Complete integration |
| Regime Detection | ⚠️ OVER-BUILT (4+ versions) | Multiple files | Consolidate to one |
| Online Learning Engine | ✅ FUNCTIONAL, ⚠️ NAIVE | `optimization/online_learning_engine.py` | Fix gradient estimation |
| IC Calculator | ✅ FUNCTIONAL, ✅ INTEGRATED | `analytics/ic_calculator.py` | Working correctly |

---

## Phase 1: Connect Existing Components (Priority: HIGH)

### Project 1.1: Integrate Signal Decay Tracker

**Problem**: Signal decay tracker calculates alpha half-lives but doesn't influence trading decisions.

**Solution**: Wire decay metrics to factor weight adjustment.

**Files to Modify**:
- `optimization/recalibration_orchestrator.py` - Add decay-weighted IC calculation
- `signals/polymarket/signal_engine.py` - Reduce weight of decaying signals

**Implementation**:
```python
# In recalibration_orchestrator.py
from polytrader.backtest.signal_decay_tracker import SignalDecayTracker

def _compute_decay_adjusted_ic(self, factor: str, raw_ic: float) -> float:
    """Discount IC by signal decay rate."""
    decay_stats = self.decay_tracker.get_decay_stats(factor)
    if decay_stats and decay_stats.half_life_hours:
        # Signals with faster decay get lower weights
        decay_penalty = min(1.0, decay_stats.half_life_hours / 24.0)
        return raw_ic * decay_penalty
    return raw_ic
```

**Outcome**: Factors losing predictive power automatically get downweighted.

**Effort**: 2-3 days

---

### Project 1.2: Integrate Capacity Analyzer

**Problem**: Capacity analyzer models market impact but position sizes ignore it.

**Solution**: Cap position sizes at analyzer's recommended maximum.

**Files to Modify**:
- `risk/position_sizer.py` - Add capacity constraint
- `execution/polymarket/adaptive_execution_manager.py` - Use capacity for urgency decisions

**Implementation**:
```python
# In position_sizer.py
from polytrader.backtest.capacity_analyzer import CapacityAnalyzer

def calculate_position_size(self, market_id: str, signal_strength: float) -> float:
    base_size = self._base_calculation(signal_strength)

    # Apply capacity constraint
    capacity = self.capacity_analyzer.get_market_capacity(market_id)
    if capacity and capacity.max_capital:
        max_size = capacity.max_capital * 0.1  # Never exceed 10% of capacity
        base_size = min(base_size, max_size)

    return base_size
```

**Outcome**: Avoids overtrading illiquid markets, reduces slippage.

**Effort**: 2-3 days

---

### Project 1.3: Consolidate Regime Detection

**Problem**: 4+ regime detectors exist but operate independently.

**Current Locations**:
- `analytics/regime_detection.py`
- `signals/polymarket/strategies/volatility_regime_strategy.py`
- `analytics/market_regime_detector.py`
- `optimization/regime_aware_optimizer.py`

**Solution**: Create single `RegimeService` that others consume.

**Files to Create/Modify**:
- `core/regime_service.py` - Single source of truth for current regime
- Delete or deprecate redundant implementations

**Implementation**:
```python
# core/regime_service.py
class RegimeService:
    """Single source of truth for market regime."""

    def __init__(self, database: Database):
        self._current_regime: Optional[MarketRegime] = None
        self._regime_history: list[RegimeChange] = []

    def get_current_regime(self) -> MarketRegime:
        """Get current regime (cached, updated every 5 min)."""
        return self._current_regime

    def get_regime_adjusted_params(self, base_params: dict) -> dict:
        """Adjust strategy parameters for current regime."""
        if self._current_regime == MarketRegime.HIGH_VOLATILITY:
            return {**base_params, "position_scale": 0.5}
        return base_params
```

**Outcome**: Consistent regime signal across all components, easier maintenance.

**Effort**: 3-4 days

---

## Phase 2: Fix Core Learning Mechanism (Priority: HIGH)

### Project 2.1: Improve Gradient Estimation

**Problem**: Current gradient estimation is naive:
```python
# Current (problematic)
gradient = 0.1 * avg_reward / abs(current_value + 1e-6)
```

This doesn't account for:
- Sample size (10 trades treated same as 1000)
- Parameter sensitivity (no differentiation)
- Cross-correlation between parameters

**Solution**: Implement likelihood-ratio gradient estimation with confidence intervals.

**Files to Modify**:
- `optimization/online_learning_engine.py` - Replace gradient computation

**Implementation**:
```python
def _compute_gradient(
    self,
    param_name: str,
    rewards: list[float],
    param_values: list[float],
) -> tuple[float, float]:  # gradient, confidence
    """
    Compute gradient using likelihood-ratio method.

    Returns gradient and confidence (0-1) based on sample size.
    """
    n = len(rewards)
    if n < 20:
        # Insufficient data - return zero with low confidence
        return 0.0, n / 100.0

    # Standardize rewards
    reward_mean = np.mean(rewards)
    reward_std = np.std(rewards) + 1e-6
    standardized = [(r - reward_mean) / reward_std for r in rewards]

    # Compute correlation between param value and reward
    correlation = np.corrcoef(param_values, standardized)[0, 1]

    # Gradient proportional to correlation, scaled by learning rate
    gradient = correlation * self.learning_rate

    # Confidence based on sample size and correlation significance
    # Using Fisher transformation for correlation CI
    fisher_z = 0.5 * np.log((1 + correlation) / (1 - correlation))
    se = 1.0 / np.sqrt(n - 3)
    z_stat = abs(fisher_z) / se
    confidence = min(1.0, z_stat / 2.0)  # z > 2 = high confidence

    return gradient, confidence
```

**Outcome**: Gradients only applied when statistically significant.

**Effort**: 4-5 days

---

### Project 2.2: Implement Minimum Sample Size Gates

**Problem**: Learning from 10-20 trades is statistically meaningless.

**Solution**: Add sample size gates at every learning touchpoint.

**Files to Modify**:
- `optimization/online_learning_engine.py` - Add min_samples parameter
- `optimization/recalibration_orchestrator.py` - Enforce minimums
- `analytics/ic_calculator.py` - Return confidence alongside IC

**Implementation**:
```python
# In online_learning_engine.py
class OnlineLearningEngine:
    def __init__(
        self,
        min_samples_for_update: int = 100,  # Was effectively 10-20
        min_samples_for_confidence: int = 50,
        ...
    ):
        self.min_samples_for_update = min_samples_for_update

    def should_update(self, strategy_name: str) -> tuple[bool, str]:
        """Check if we have enough samples to update."""
        sample_count = self._get_sample_count(strategy_name)

        if sample_count < self.min_samples_for_update:
            return False, f"Need {self.min_samples_for_update} samples, have {sample_count}"

        return True, "Sufficient samples"
```

**Outcome**: No parameter updates until statistical significance possible.

**Important Note**: This means learning will be slow initially. That's correct. The alternative (learning from noise) is worse.

**Effort**: 2-3 days

---

## Phase 3: Create Feedback Loops (Priority: MEDIUM)

### Project 3.1: Factor Correlation Monitoring

**Problem**: Highly correlated factors get redundant weight, hurting diversification.

**Solution**: Monitor factor correlations, flag redundancy, suggest consolidation.

**Files to Create**:
- `analytics/factor_correlation_monitor.py` - Track rolling correlations

**Implementation**:
```python
class FactorCorrelationMonitor:
    """Monitor correlations between factor signals."""

    def __init__(self, correlation_threshold: float = 0.7):
        self.threshold = correlation_threshold
        self._correlation_matrix: Optional[pd.DataFrame] = None

    def update(self, factor_signals: pd.DataFrame) -> None:
        """Update correlation matrix with new signals."""
        self._correlation_matrix = factor_signals.corr()

    def get_redundant_pairs(self) -> list[tuple[str, str, float]]:
        """Find factor pairs with correlation above threshold."""
        redundant = []
        for i, factor_a in enumerate(self._correlation_matrix.columns):
            for factor_b in self._correlation_matrix.columns[i+1:]:
                corr = self._correlation_matrix.loc[factor_a, factor_b]
                if abs(corr) > self.threshold:
                    redundant.append((factor_a, factor_b, corr))
        return redundant

    def suggest_factor_grouping(self) -> dict[str, list[str]]:
        """Suggest factor groups based on correlation clustering."""
        # Use hierarchical clustering to group correlated factors
        ...
```

**Outcome**: Identifies when multiple factors are providing same signal.

**Effort**: 3-4 days

---

### Project 3.2: Performance Attribution System

**Problem**: No clear visibility into which factors/strategies actually contribute to PnL.

**Solution**: Build attribution system that tracks contribution per factor.

**Files to Create**:
- `analytics/performance_attribution.py` - Track per-factor contribution

**Implementation**:
```python
class PerformanceAttributor:
    """Attribute PnL to individual factors and strategies."""

    def attribute_trade(
        self,
        trade_outcome: TradeOutcome,
        factor_signals: dict[str, float],
    ) -> dict[str, float]:
        """
        Attribute trade PnL to contributing factors.

        Uses signal strength as attribution weight.
        """
        total_signal = sum(abs(v) for v in factor_signals.values())
        if total_signal == 0:
            return {}

        attribution = {}
        for factor, signal in factor_signals.items():
            weight = abs(signal) / total_signal
            attribution[factor] = trade_outcome.pnl * weight

        return attribution

    def get_factor_contribution(
        self,
        factor: str,
        lookback_days: int = 30,
    ) -> FactorContribution:
        """Get cumulative contribution metrics for a factor."""
        ...
```

**Outcome**: Know exactly which factors are making/losing money.

**Effort**: 4-5 days

---

## Phase 4: Make Strategies Stateful (Priority: MEDIUM-LOW)

### Project 4.1: Enable Learning for Production Strategies

**Problem**: Most production strategies have `is_stateful = False`.

**Solution**: Implement `update_state()` for top-performing strategies.

**Priority Order** (based on signal generation frequency):
1. `mean_reversion_value_strategy` - Already generating signals
2. `momentum_value_strategy` - High potential
3. `statistical_arbitrage_strategy` - Real-time critical
4. `sentiment_mean_reversion_strategy` - Data-rich

**Implementation Pattern** (from learning_strategy.py):
```python
@property
def is_stateful(self) -> bool:
    return True

def update_state(self, result: StrategyResult, outcome: TradeOutcome) -> None:
    # Track performance by market condition
    condition = self._classify_market_condition(result)

    if outcome.was_profitable:
        self._condition_performance[condition]["wins"] += 1
    else:
        self._condition_performance[condition]["losses"] += 1

    # Adjust confidence for this condition
    self._learned_confidence[condition] = self._compute_confidence(condition)
```

**Outcome**: Strategies adapt to market conditions over time.

**Important Note**: This will be slow to show results. Need 100+ trades per strategy to be meaningful.

**Effort**: 2-3 days per strategy

---

## Phase 5: Long-Term Improvements (Priority: LOW)

### Project 5.1: Counterfactual Learning

**Problem**: System only learns from executed trades, not missed opportunities.

**Solution**: Track "paper trades" for signals that weren't executed.

**Note**: Defer until trade volume is higher. Need actual trades working first.

---

### Project 5.2: Multi-Armed Bandit for Strategy Selection

**Problem**: Fixed strategy weights don't adapt to which strategies are currently working.

**Solution**: Use Thompson Sampling or UCB for strategy selection.

**Note**: Defer until multiple strategies are generating trades.

---

## Implementation Timeline

### Month 1: Foundation (Projects 1.1, 1.2, 1.3)
- Week 1-2: Integrate signal decay tracker
- Week 2-3: Integrate capacity analyzer
- Week 3-4: Consolidate regime detection

### Month 2: Core Learning (Projects 2.1, 2.2)
- Week 1-3: Improve gradient estimation
- Week 3-4: Implement sample size gates

### Month 3: Feedback Loops (Projects 3.1, 3.2)
- Week 1-2: Factor correlation monitoring
- Week 3-4: Performance attribution

### Month 4+: Strategy Learning (Project 4.1)
- Enable stateful learning for strategies as trade volume increases

---

## Success Metrics

| Metric | Current | Target (6mo) | How Measured |
|--------|---------|--------------|--------------|
| Unused components | 2 (decay, capacity) | 0 | Code audit |
| Regime detectors | 4+ | 1 | Code audit |
| Min samples for learning | ~20 | 100 | Config check |
| Strategies with learning | 1 (example) | 4 | `is_stateful` count |
| Factor correlation monitoring | None | Active | Dashboard |
| Performance attribution | None | Per-trade | Reports |

---

## Key Principles

1. **Connect before creating** - Use existing functional code before building new
2. **Statistical rigor** - No learning from insufficient samples
3. **Gradual rollout** - Enable learning per-strategy as volume increases
4. **Measurable outcomes** - Every project has clear success criteria
5. **Patience over speed** - Learning systems take time; premature updates are worse than none

---

## Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Overfitting to recent trades | Walk-forward validation (already exists), decay penalties |
| Parameter instability | Confidence-weighted updates, minimum sample gates |
| Correlated factor explosion | Correlation monitoring, clustering, redundancy flagging |
| Regime changes invalidating learning | Regime-conditional parameters, shorter lookback windows |
| Low trade volume delays learning | Accept this. Patience > noise-fitting |

---

## What NOT to Build

1. **More regime detectors** - We have 4+, need to consolidate
2. **Complex ML models** - Need trade volume first
3. **Real-time learning** - Updates should be batched, not per-trade
4. **Separate learning service** - Integrate into existing orchestration
5. **New databases for learning state** - Use existing `trade_outcomes` table

---

## Immediate Next Steps

1. **Read and understand** signal_decay_tracker.py and capacity_analyzer.py
2. **Create integration ticket** for Project 1.1 (signal decay → factor weights)
3. **Add monitoring** for current learning activity (are gradients being computed?)
4. **Verify trade_outcomes table** is being populated correctly
