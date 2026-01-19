# Microstructure & Strategy Enhancement - Implementation Plan

## Overview

Implementing Agent 15: Microstructure & Strategy Enhancement to differentiate from execution-only tools and leverage our quantitative advantage.

**Priority**: P1 - High  
**Estimated Time**: 8-12 hours  
**Status**: In Progress

---

## Phase 1: Enhanced Orderbook Microstructure Signals ⏳

### New Dataclasses

```python
@dataclass
class LiquidityEvent:
    """Sudden liquidity change detection."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    event_type: str  # "ADD", "REMOVE", "SPIKE"
    side: str  # "BID", "ASK", "BOTH"
    size_change: Decimal  # Absolute change in depth
    pct_change: float  # Percentage change
    price_level: Decimal  # Price where event occurred
    duration_seconds: int  # How long the change lasted
    is_sustained: bool  # Still present after 5 minutes

@dataclass
class HiddenOrderSignal:
    """Iceberg/hidden order detection."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    side: str  # "BID" or "ASK"
    estimated_size: Decimal  # Estimated hidden size
    confidence: float  # 0-1, how confident we are
    indicators: dict[str, float]  # Individual detection signals
    price_level: Decimal  # Where the hidden order likely is

@dataclass
class FlowToxicity:
    """Order flow toxicity (adverse selection risk)."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    toxicity_score: float  # 0-1, higher = more toxic
    vpin: float  # Volume-Synchronized PIN
    trade_imbalance: float  # -1 to 1
    adverse_selection_prob: float  # 0-1
    components: dict[str, float]  # Individual metrics
```

### New Methods for OrderbookAnalyzer

```python
def detect_liquidity_events(
    self,
    market_id: str,
    outcome_id: str,
    lookback_window: int = 10,
    threshold_pct: float = 0.10
) -> list[LiquidityEvent]:
    """Detect sudden liquidity changes (>10% by default)."""

def estimate_market_impact(
    self,
    snapshot: OrderbookSnapshot,
    trade_size: Decimal,
    side: str,
    model: str = "sqrt"
) -> Decimal:
    """Enhanced slippage estimation with multiple models."""

def calculate_flow_toxicity(
    self,
    market_id: str,
    outcome_id: str,
    window_trades: int = 50
) -> FlowToxicity:
    """Calculate VPIN and adverse selection metrics."""

def detect_hidden_orders(
    self,
    market_id: str,
    outcome_id: str
) -> list[HiddenOrderSignal]:
    """Infer iceberg orders from fill patterns."""

def calculate_microstructure_noise(
    self,
    market_id: str,
    outcome_id: str,
    lookback_minutes: int = 30
) -> float:
    """Estimate bid-ask bounce vs true price moves."""
```

---

## Phase 2: Microstructure-Based Strategies ⏸️

### New File: `microstructure_strategies.py`

```python
class ImbalanceReversionStrategy(BaseStrategy):
    """Trade against extreme order imbalances (mean reversion)."""

class InformedFlowFollowingStrategy(BaseStrategy):
    """Follow direction of informed/whale orders."""

class LiquidityProvisionStrategy(BaseStrategy):
    """Market make when spreads widen."""

class QuoteStuffingDetector(BaseStrategy):
    """Avoid markets with manipulative activity."""
```

---

## Phase 3: Strategy Comparison Framework ⏸️

### Enhancements to StrategySelector

```python
@dataclass
class StrategyComparison:
    """Live strategy performance comparison."""
    lookback_days: int
    strategies: dict[str, StrategyMetrics]
    best_strategy: str
    confidence: float
    regime: MarketRegime

@dataclass
class StrategyMetrics:
    """Risk-adjusted performance metrics."""
    strategy_name: str
    total_trades: int
    win_rate: float
    total_pnl: Decimal
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown: float
    avg_drawdown: float
    recovery_days: int
    profit_factor: float
    factor_attribution: dict[str, float]

@dataclass
class MarketRegime:
    """Current market regime classification."""
    regime_type: str  # "TRENDING", "MEAN_REVERTING", "VOLATILE", "QUIET"
    confidence: float
    duration_hours: int
    indicators: dict[str, float]

# New methods
def compare_strategies_live(self, lookback_days: int = 30) -> StrategyComparison
def calculate_strategy_metrics(self, strategy_name: str) -> StrategyMetrics
def detect_regime_shift(self) -> MarketRegime
def recommend_strategy_mix(self, market_conditions: dict) -> dict[str, float]
def calculate_factor_attribution(self, strategy_name: str) -> dict[str, float]
```

---

## Phase 4: Advanced Factor Engineering ⏸️

### New Factors for `factor_calculator.py`

```python
# Add to MarketFactors dataclass
price_impact_asymmetry: Optional[float] = None  # Buy vs sell impact ratio
effective_spread: Optional[float] = None  # Actual transaction costs
realized_spread: Optional[float] = None  # Informed vs uninformed
quote_slope: Optional[float] = None  # Depth curve steepness
flow_correlation: Optional[float] = None  # Order flow across outcomes
liquidity_score: Optional[float] = None  # Overall liquidity quality
toxicity_score: Optional[float] = None  # Flow toxicity

# New calculation methods
async def _calculate_price_impact_asymmetry(self, market_id: str) -> Optional[float]
async def _calculate_effective_spread(self, market_id: str) -> Optional[float]
async def _calculate_realized_spread(self, market_id: str) -> Optional[float]
async def _calculate_quote_slope(self, market_id: str) -> Optional[float]
async def _calculate_flow_correlation(self, market_id: str) -> Optional[float]
```

---

## Phase 5: Visualization & Diagnostics ⏸️

### New File: `microstructure_viz.py`

```python
class MicrostructureVisualizer:
    """Visualization utilities for orderbook and strategy analysis."""
    
    def render_depth_chart_ascii(
        self,
        snapshot: OrderbookSnapshot,
        width: int = 60
    ) -> str:
        """ASCII depth chart for logs."""
    
    def render_depth_chart_svg(
        self,
        snapshot: OrderbookSnapshot,
        width: int = 800,
        height: int = 400
    ) -> str:
        """SVG depth chart for dashboards."""
    
    def render_flow_heatmap(
        self,
        market_id: str,
        outcome_id: str,
        hours: int = 24
    ) -> str:
        """Order flow heatmap over time."""
    
    def render_strategy_comparison(
        self,
        comparison: StrategyComparison
    ) -> str:
        """Strategy performance comparison chart."""
    
    def render_factor_importance(
        self,
        attribution: dict[str, float]
    ) -> str:
        """Factor attribution bar chart."""
    
    def render_regime_diagram(
        self,
        regime_history: list[MarketRegime]
    ) -> str:
        """Regime transition diagram."""
```

---

## Phase 6: Strategy Metadata ⏸️

### New Dataclass

```python
@dataclass
class StrategyMetadata:
    """Comprehensive strategy documentation."""
    name: str
    description: str
    version: str
    author: str
    
    # Market conditions
    best_market_conditions: list[str]  # ["high_volume", "trending"]
    avoid_conditions: list[str]  # ["low_liquidity", "pre_resolution"]
    
    # Trading characteristics
    typical_hold_period: str  # "minutes", "hours", "days"
    min_hold_period: timedelta
    max_hold_period: timedelta
    risk_level: str  # "low", "medium", "high"
    
    # Requirements
    required_signals: list[str]  # ["orderbook", "whale_activity"]
    min_liquidity_tier: str  # "HIGH", "MEDIUM"
    min_time_to_close_hours: int
    
    # Historical performance
    historical_sharpe: Optional[float] = None
    win_rate: Optional[float] = None
    avg_trade_duration: Optional[timedelta] = None
    max_drawdown: Optional[float] = None
    
    # Configuration
    parameters: dict[str, Any] = field(default_factory=dict)
```

---

## Phase 7: Configuration ⏸️

### New Settings (add to config.py)

```python
# Microstructure analysis
orderbook_snapshot_interval_seconds: int = 10
liquidity_event_threshold_pct: float = 0.10
flow_toxicity_window_trades: int = 50
market_impact_model: str = "sqrt"  # "linear", "sqrt", "powerlaw"
hidden_order_detection_enabled: bool = True
microstructure_noise_window_minutes: int = 30

# Strategy comparison
strategy_evaluation_window_days: int = 30
min_trades_for_evaluation: int = 10
regime_detection_lookback_days: int = 7
regime_detection_enabled: bool = True
factor_attribution_enabled: bool = True

# Performance thresholds
min_sharpe_for_selection: float = 0.5
max_drawdown_threshold: float = 0.25
min_win_rate: float = 0.45
```

---

## Implementation Order (Recommended)

### Week 1: Core Microstructure (High Value)
1. ✅ **Liquidity Event Detection** - Critical for market quality
2. ✅ **Enhanced Market Impact** - Improves execution
3. ✅ **Flow Toxicity Calculation** - Risk management
4. ⏸️ **Hidden Order Detection** - Alpha generation

### Week 2: Strategy Framework (High Value)
5. ⏸️ **Strategy Metadata System** - Foundation
6. ⏸️ **Strategy Comparison Framework** - Critical feature
7. ⏸️ **Regime Detection** - Adaptive selection
8. ⏸️ **Factor Attribution** - Performance analysis

### Week 3: Strategies & Visualization (Medium Value)
9. ⏸️ **Microstructure Strategies** - New alpha sources
10. ⏸️ **Visualization Tools** - Diagnostics
11. ⏸️ **Microstructure Factors** - Enhanced factors
12. ⏸️ **Integration Testing** - Production readiness

---

## Success Metrics

### Performance
- [ ] Liquidity event detection: < 100ms latency
- [ ] Market impact estimation: < 50ms latency
- [ ] Flow toxicity calculation: < 200ms latency
- [ ] Strategy comparison: < 5s for 30-day analysis

### Accuracy
- [ ] Regime detection: >70% accuracy (backtest validation)
- [ ] Hidden order detection: >60% precision
- [ ] Market impact: <20% error vs actual slippage
- [ ] Factor attribution: Explains >60% of returns

### Adoption
- [ ] Strategy comparison provides clear winner 80%+ of time
- [ ] Microstructure signals integrated into 5+ strategies
- [ ] Visualization tools used in production monitoring
- [ ] Documentation complete for all new features

---

## Current Status

### Completed ✅
- Plan document created
- Requirements analyzed
- Implementation order defined

### In Progress ⏳
- **Phase 1**: Enhanced orderbook microstructure signals
  - Currently implementing liquidity event detection
  
### Pending ⏸️
- Phases 2-7 (see implementation order above)

---

## Next Actions

1. **Implement liquidity event detection** (1-2 hours)
2. **Enhance market impact estimation** (1 hour)
3. **Implement flow toxicity calculation** (2 hours)
4. **Test and integrate Phase 1** (1 hour)
5. **Move to Phase 2: Strategy metadata** (2 hours)

---

## Notes

- This is a large enhancement touching multiple systems
- Recommend implementing in phases with testing between
- Phase 1 (microstructure) provides immediate value
- Phase 2 (strategy comparison) is the key differentiator
- Phases 3-7 can be done incrementally

**Estimated Total Time**: 8-12 hours for core features (Phases 1-2)  
**Extended Features**: +6-8 hours (Phases 3-7)
