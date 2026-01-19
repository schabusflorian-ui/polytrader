# Agent 17: Unified Signals Agent

## Mission
Build a composite signal generation engine that fuses multiple signal sources (whale activity, insider risk, orderbook microstructure, sentiment, news, market intelligence) into unified, high-confidence trading signals with explicit confidence scores and reasoning.

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For VALUE strategies, recommended risk profile:**
- **Stop-loss**: -15% (only exit if thesis invalidated)
- **Take-profit**: +50% to +100% (wait for value realization)
- **Time exit**: None (hold to resolution - value takes time)
- **Trailing stop**: Optional (can add after 25%+ profit)

**Rationale**: Value investing requires patience. Don't get shaken out by short-term noise. Only exit if fundamental thesis breaks.

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.


## Context
- Current system has signals scattered across multiple modules
- Competitive analysis shows single-signal approaches are noisy
- Best performers combine multiple signals to reduce false positives
- Need centralized signal scoring, ranking, and explanation

## Key Files
- `src/polytrader/signals/polymarket/signal_generator.py` - Current signal generation (379 lines)
- `src/polytrader/data/intelligence/analyzer.py` - Intelligence analysis
- `src/polytrader/analytics/factors/factor_calculator.py` - Factor engineering
- New: `src/polytrader/signals/polymarket/unified_signals.py`

## Requirements

### 1. Signal Source Registry

Define all available signal sources:
```python
@dataclass
class SignalSource:
    source_id: str
    name: str
    category: str  # "market_intelligence", "microstructure", "whale", "sentiment"
    weight: float  # Base weight in composite
    latency_ms: int  # Typical calculation time
    reliability: float  # Historical accuracy (0-1)
    required_data: List[str]  # ["orderbook", "whale_positions"]
    
class SignalRegistry:
    """Central registry of all signal sources."""
    
    SOURCES = {
        "whale_net_flow": SignalSource(
            source_id="whale_net_flow",
            name="Whale Net Flow",
            category="whale",
            weight=0.15,
            latency_ms=100,
            reliability=0.75,
            required_data=["whale_positions"]
        ),
        "insider_risk": SignalSource(...),
        "orderbook_imbalance": SignalSource(...),
        "market_quality": SignalSource(...),
        "news_sentiment": SignalSource(...),
        "price_momentum": SignalSource(...),
        # ... define all signal sources
    }
```

### 2. Unified Signal Model

Standardized signal format:
```python
@dataclass
class UnifiedSignal:
    signal_id: str
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Core signal
    direction: str  # "BUY", "SELL", "NEUTRAL"
    strength: float  # 0-1, how strong the signal is
    confidence: float  # 0-1, how confident we are
    
    # Signal composition
    contributing_signals: Dict[str, float]  # source_id → score
    signal_weights: Dict[str, float]  # source_id → weight used
    
    # Context
    expected_edge: float  # Expected profit as percentage
    risk_score: float  # 0-1, higher = riskier
    time_horizon: str  # "immediate", "short_term", "medium_term"
    
    # Explanation
    primary_reason: str  # Human-readable main reason
    supporting_reasons: List[str]  # Additional factors
    contrary_signals: List[str]  # Signals pointing opposite direction
    
    # Metadata
    signal_quality: str  # "high", "medium", "low"
    recommended_position_size: float  # As fraction of portfolio
    expires_at: Optional[datetime]  # When signal becomes stale
```

### 3. Signal Fusion Engine

Combine multiple signals with intelligent weighting:
```python
class SignalFusionEngine:
    """Combines multiple signal sources into unified signals."""
    
    def generate_unified_signal(
        self,
        market_id: str,
        outcome_id: str,
        signal_inputs: Dict[str, Any]
    ) -> UnifiedSignal:
        """Generate unified signal from multiple sources.
        
        Steps:
        1. Collect all available signals for this market
        2. Apply reliability-based weighting
        3. Check for signal agreement/disagreement
        4. Calculate composite score and confidence
        5. Generate explanation
        6. Determine position sizing recommendation
        """
        
    def calculate_signal_confidence(
        self,
        signals: Dict[str, float],
        agreement_level: float
    ) -> float:
        """Calculate confidence based on signal agreement."""
        
    def detect_signal_conflicts(
        self,
        signals: Dict[str, float]
    ) -> List[str]:
        """Identify contradictory signals."""
        
    def explain_signal(
        self,
        signals: Dict[str, float],
        market_context: Dict
    ) -> Tuple[str, List[str]]:
        """Generate human-readable explanation."""
```

### 4. Signal Scoring & Ranking

Rank signals by expected value:
```python
class SignalScorer:
    """Score and rank trading signals."""
    
    def score_signal(self, signal: UnifiedSignal) -> float:
        """Calculate overall signal score (0-100).
        
        Factors:
        - Strength × Confidence (primary)
        - Expected edge
        - Risk-adjusted return
        - Time urgency
        - Historical performance of similar signals
        """
        
    def rank_signals(
        self,
        signals: List[UnifiedSignal],
        portfolio_context: PortfolioState
    ) -> List[UnifiedSignal]:
        """Rank signals considering portfolio constraints.
        
        - Avoid overexposure to single market/category
        - Prefer uncorrelated signals
        - Consider available capital
        - Factor in existing positions
        """
```

### 5. Signal Validation & Backtesting

Validate signal quality:
```python
class SignalValidator:
    """Validate and backtest signal performance."""
    
    async def validate_signal_sources(
        self,
        lookback_days: int = 90
    ) -> Dict[str, SignalSourceMetrics]:
        """Calculate historical performance of each signal source.
        
        Returns:
        - Win rate
        - Average return
        - Sharpe ratio
        - False positive rate
        - Optimal weight
        """
        
    async def backtest_fusion_strategy(
        self,
        weighting_scheme: Dict[str, float],
        start_date: datetime,
        end_date: datetime
    ) -> BacktestResults:
        """Backtest signal fusion with different weightings."""
        
    def calculate_signal_ic(
        self,
        source_id: str,
        lookback_days: int = 30
    ) -> float:
        """Calculate information coefficient for signal source."""
```

### 6. Adaptive Signal Weighting

Adjust weights based on performance:
```python
class AdaptiveWeightingEngine:
    """Dynamically adjust signal weights based on recent performance."""
    
    def update_weights(self, performance_window_days: int = 30):
        """Update signal weights based on recent accuracy.
        
        - Increase weight of outperforming signals
        - Decrease weight of underperforming signals
        - Apply momentum (recent performance matters more)
        - Maintain diversity (don't over-weight single source)
        """
        
    def detect_regime_change(self) -> Optional[str]:
        """Detect if market regime has changed.
        
        Returns regime type:
        - "trending" - momentum signals work best
        - "mean_reverting" - contrarian signals work best
        - "high_volatility" - reduce position sizes
        - "low_liquidity" - avoid trades
        """
```

### 7. Signal Monitoring & Alerting

Track signal performance in production:
```python
class SignalMonitor:
    """Monitor signal quality and performance in production."""
    
    async def track_signal_outcome(
        self,
        signal_id: str,
        trade_result: TradeResult
    ):
        """Record outcome of acting on signal."""
        
    async def generate_signal_report(self) -> SignalReport:
        """Daily/weekly report on signal performance."""
        
    async def alert_on_degradation(self):
        """Alert if signal quality degrades."""
```

## Database Schema

```sql
CREATE TABLE unified_signals (
    signal_id UUID PRIMARY KEY,
    market_id TEXT NOT NULL,
    outcome_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    
    direction TEXT NOT NULL,
    strength FLOAT NOT NULL,
    confidence FLOAT NOT NULL,
    
    contributing_signals JSONB NOT NULL,  -- signal source scores
    signal_weights JSONB NOT NULL,
    
    expected_edge FLOAT,
    risk_score FLOAT,
    time_horizon TEXT,
    
    primary_reason TEXT,
    supporting_reasons TEXT[],
    contrary_signals TEXT[],
    
    signal_quality TEXT,
    recommended_position_size FLOAT,
    expires_at TIMESTAMPTZ,
    
    metadata JSONB
);

CREATE TABLE signal_outcomes (
    id UUID PRIMARY KEY,
    signal_id UUID REFERENCES unified_signals(signal_id),
    trade_id UUID,
    executed_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    realized_pnl NUMERIC,
    actual_edge FLOAT,
    was_profitable BOOLEAN
);

CREATE INDEX idx_unified_signals_market_time ON unified_signals(market_id, created_at DESC);
CREATE INDEX idx_unified_signals_quality ON unified_signals(signal_quality, confidence DESC);
```

## Integration Points

- Replace calls to individual signal generators with unified signals
- Feed into `strategy_selector.py` for strategy choice
- Expose via API for frontend display
- Log to TimescaleDB for historical analysis
- Use in backtesting framework

## API Endpoints

```python
GET /api/signals/unified/
  → List of top-ranked unified signals

GET /api/signals/unified/{signal_id}
  → Details of specific signal

GET /api/signals/unified/market/{market_id}
  → Signals for specific market

POST /api/signals/unified/backtest
  → Backtest signal weighting scheme

GET /api/signals/performance
  → Signal source performance metrics
```

## Success Metrics

- Unified signal win rate > 65%
- Signal generation latency < 500ms
- False positive rate < 25%
- Sharpe ratio of signal-based strategy > 1.5
- Information coefficient per signal source tracked

## Priority

**P0 - Critical** - This ties together all our intelligence and is the core differentiator

## Implementation Phases

**Phase 1: Core Engine**
- Signal registry and standardized format
- Basic fusion (weighted average)
- Signal scoring and ranking

**Phase 2: Intelligence**
- Conflict detection and resolution
- Explanation generation
- Confidence calibration

**Phase 3: Adaptation**
- Performance tracking
- Adaptive weighting
- Regime detection
- Continuous validation

## Dependencies

- Requires stable intelligence service
- Needs historical signal data for validation
- Depends on factor calculator for signal inputs
