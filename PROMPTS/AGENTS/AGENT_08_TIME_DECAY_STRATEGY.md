# Agent 08: Time Decay & Convergence Modeling

**Role**: Model how prices behave as markets approach expiry and optimize entry timing  
**Priority**: 🟡 MEDIUM - Enhancement to existing strategies  
**Estimated Effort**: 5-7 days

## Context

Research shows different market types have different price convergence patterns as expiry approaches. Sports markets converge quickly (1-2 hours before event), political markets have slow convergence, crypto markets can be volatile until the last minute. **Timing matters** - entering too early means capital tied up, too late means missing the move.

## 📊 Historical Data Available

**IMPORTANT: Large backfill completed!**

You now have access to **190,000+ OHLCV bars** covering 11,000+ markets:
- **Timeframe**: 5-minute bars
- **Coverage**: January 17-19, 2026 (47+ hours)
- **Markets**: 11,043 markets with data
- **Quality**: Sufficient for convergence pattern analysis

**How to Access**:
1. **In Analysis**: Use `OHLCVBarRepository` to query historical bars
2. **In Strategies**: Data available via `market_data.ohlcv_data`
3. **For Backtests**: Automatically loaded by `BacktestEngine`

**See**: `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` for complete examples

**Use Cases for Time Decay Modeling**:
- Analyze price convergence rates as expiry approaches
- Identify category-specific decay patterns
- Measure volatility changes over time
- Optimize entry timing based on historical patterns

## Your Mission

Build time decay models that predict convergence behavior and optimize entry/exit timing for maximum capital efficiency.

## Deliverables

### 1. Time Decay Analyzer (`src/polytrader/signals/polymarket/time_decay_analyzer.py`)

**NEW COMPONENT:**

```python
class TimeDecayAnalyzer:
    """Model price convergence patterns as markets approach expiry."""
    
    def calculate_convergence_rate(self, market: Market) -> ConvergenceModel:
        """
        How fast should price converge to true value?
        
        Factors:
        - Time remaining (non-linear - accelerates near end)
        - Market type (sports vs politics vs crypto)
        - Liquidity tier (illiquid converges slower)
        - Current price volatility
        - Information flow rate (news frequency)
        
        Output: Expected convergence speed (price change per hour)
        """
    
    def estimate_optimal_entry_time(
        self, 
        signal: Signal, 
        market: Market
    ) -> OptimalTiming:
        """
        When should we enter this position?
        
        Tradeoffs:
        - Enter early: More time for edge to realize, but capital tied up
        - Enter late: Capital efficient, but might miss move
        
        Calculate optimal entry based on:
        - Signal strength vs time remaining
        - Expected convergence pattern
        - Opportunity cost (other markets available?)
        - Liquidity windows (when is volume highest?)
        
        Output: Recommended entry time + confidence
        """
    
    def predict_price_path(
        self, 
        market: Market, 
        current_price: Decimal
    ) -> PricePath:
        """
        Expected price trajectory until expiry.
        
        Model:
        - Mean path (most likely)
        - Confidence bands (25th-75th percentile)
        - Volatility envelope
        - Key inflection points (news events, debates, etc)
        
        Used for:
        - Setting profit targets
        - Estimating hold time
        - Position sizing
        """
    
    def detect_acceleration_phase(self, market: Market) -> bool:
        """
        Has market entered final convergence phase?
        
        Indicators:
        - Volatility increase
        - Volume surge
        - Price trending strongly toward outcome
        - Time to close < threshold (category-dependent)
        
        If yes: Consider exiting positions (convergence nearly complete)
        """
```

### 2. Category-Specific Models

**Build separate models for major categories:**

```python
class SportsConvergenceModel:
    """
    Sports markets (NBA, NFL, etc):
    - Sharp convergence 1-2 hours before game
    - Injury news causes discontinuous jumps
    - In-game markets converge within minutes
    - High information flow rate
    """
    
    def get_optimal_entry_window(self) -> tuple[timedelta, timedelta]:
        """Return: (earliest_entry, latest_entry) relative to event start."""
        return (timedelta(hours=4), timedelta(hours=1))

class CryptoConvergenceModel:
    """
    Crypto markets (Bitcoin price, etc):
    - High volatility until last minute
    - Can have flash moves near expiry
    - Mean-reverting within convergence band
    - Very high liquidity (bot-dominated)
    """
    
    def get_optimal_entry_window(self) -> tuple[timedelta, timedelta]:
        """Crypto is fast-moving, enter closer to expiry."""
        return (timedelta(hours=2), timedelta(minutes=15))

class PoliticalConvergenceModel:
    """
    Political markets (elections, policy outcomes):
    - Slow convergence (days to weeks)
    - Event-driven jumps (polls, debates, news)
    - Can be inefficient for long periods
    - Lower liquidity than sports/crypto
    """
    
    def get_optimal_entry_window(self) -> tuple[timedelta, timedelta]:
        """Political markets: longer time horizons."""
        return (timedelta(days=7), timedelta(days=1))
```

### 3. Entry Timing Optimizer (`src/polytrader/signals/polymarket/entry_timing_optimizer.py`)

**NEW COMPONENT:**

```python
class EntryTimingOptimizer:
    """Optimize when to enter positions for maximum efficiency."""
    
    def should_enter_now(
        self,
        signal: Signal,
        market: Market,
        current_positions: dict[str, Position],
        account_equity: Decimal,
    ) -> TimingDecision:
        """
        Decision: Enter now, wait, or skip?
        
        Consider:
        1. Signal Strength vs Time Remaining:
           - Strong signal + far from expiry = wait (might improve)
           - Weak signal + near expiry = skip (not enough time)
           - Strong signal + near expiry = enter now
        
        2. Opportunity Cost:
           - Better opportunities available? = wait
           - Capital fully deployed? = wait
           - Idle capital + good signal = enter
        
        3. Liquidity Windows:
           - Low volume period = wait for liquidity
           - High volume period = enter now
        
        4. Expected Value:
           - EV(enter now) vs EV(wait 1 hour) vs EV(wait 4 hours)
           - Account for convergence acceleration
        """
    
    def calculate_position_horizon(self, market: Market) -> timedelta:
        """
        Expected hold time for this position.
        
        Used for:
        - Capital planning (when will capital be freed?)
        - Stop loss decisions (worthless to hold if convergence failed)
        - Portfolio construction (balance quick vs slow positions)
        """
    
    def recommend_exit_time(
        self,
        position: Position,
        market: Market,
    ) -> Optional[datetime]:
        """
        When should we exit this position?
        
        Scenarios:
        1. Convergence complete (target reached)
        2. Convergence unlikely (price moving wrong way near expiry)
        3. Better opportunity elsewhere (rebalance)
        4. Acceleration phase (take profit before final volatility)
        """
```

### 4. Integration with Existing Systems

**Enhance Trade Planner:**
```python
# In src/polytrader/signals/polymarket/trade_planner.py

def _plan_trades_new_framework(...):
    # ... existing signal generation ...
    
    # NEW: Add timing analysis
    timing_decision = self.entry_timing_optimizer.should_enter_now(
        signal=aggregated_signal,
        market=market,
        current_positions=current_positions,
        account_equity=account_equity,
    )
    
    if timing_decision.action == "WAIT":
        logger.info("signal_deferred", market_id=market.id, 
                    reason=timing_decision.reason,
                    wait_until=timing_decision.recommended_time)
        continue  # Skip this signal for now, revisit later
```

**Enhance Strategy Context:**
```python
# Add timing information to StrategyContext
@dataclass
class StrategyContext:
    # ... existing fields ...
    convergence_rate: Optional[float] = None  # NEW
    optimal_entry_window: Optional[tuple[datetime, datetime]] = None  # NEW
    expected_hold_time: Optional[timedelta] = None  # NEW
```

## Technical Specifications

### Data Models

```python
@dataclass
class ConvergenceModel:
    market_id: str
    category: str
    
    # Convergence parameters
    convergence_rate: float  # Price change per hour expected
    half_life: timedelta  # Time for 50% convergence
    acceleration_threshold: timedelta  # When does convergence accelerate?
    
    # Volatility
    volatility: float
    volatility_decay: float  # How fast volatility decreases
    
    # Confidence
    model_confidence: float
    historical_fit: float  # How well does model fit past data?

@dataclass
class OptimalTiming:
    recommended_entry: datetime
    recommended_exit: datetime
    confidence: float
    
    # Reasoning
    entry_rationale: str
    expected_hold_time: timedelta
    expected_return: float
    
    # Alternatives
    early_entry_ev: float  # EV if enter now
    on_time_entry_ev: float  # EV if enter at recommended time
    late_entry_ev: float  # EV if enter near expiry

@dataclass
class TimingDecision:
    action: str  # "ENTER", "WAIT", "SKIP"
    confidence: float
    reason: str
    recommended_time: Optional[datetime]  # If WAIT, when to reconsider

@dataclass
class PricePath:
    timestamps: list[datetime]
    mean_path: list[Decimal]
    lower_bound: list[Decimal]  # 25th percentile
    upper_bound: list[Decimal]  # 75th percentile
    volatility: list[float]
```

### Historical Data Requirements

To build convergence models, need historical data:
```sql
-- Query example
SELECT 
    market_id,
    category,
    time_to_close_hours,
    price,
    volume,
    final_outcome,
    (final_outcome - price) as convergence_error
FROM historical_prices
WHERE time_to_close_hours BETWEEN 0 AND 168  -- Last week of market
GROUP BY category, time_to_close_hours
```

## Testing Requirements

### Backtest
- Collect historical data with timestamps
- For each market, replay price path
- Test timing recommendations vs actual outcomes
- Measure: Did optimal timing beat "enter immediately"?

### Validation Metrics
- **Capital Efficiency**: Return per day of capital deployment
- **Win Rate Improvement**: Does timing increase win rate?
- **Sharpe Ratio**: Better risk-adjusted returns?

### Specific Tests
```python
def test_sports_convergence_timing():
    """Sports markets should recommend entry 1-4 hours before event."""
    
def test_political_convergence_slow():
    """Political markets should have slower convergence rates."""
    
def test_skip_weak_signals_near_expiry():
    """Should skip signals that are weak + little time remaining."""
```

## Success Metrics

- **Capital Efficiency**: 15%+ improvement in return per day of deployment
- **Position Duration**: Optimal hold time reduces by 20% (less idle capital)
- **Win Rate**: 5-10% improvement from better timing
- **Sharpe Ratio**: 10%+ improvement from timing optimization

## Implementation Priority

**Phase 1 (Day 1-2)**: Data collection & basic models
- Collect historical price paths by category
- Build simple convergence rate models
- Category-specific thresholds

**Phase 2 (Day 3-4)**: Entry timing logic
- Optimal entry calculator
- Integration with trade planner
- WAIT mechanism (defer signals)

**Phase 3 (Day 5-6)**: Exit timing & monitoring
- Exit timing recommendations
- Position horizon estimation
- Acceleration detection

**Phase 4 (Day 7)**: Backtesting & refinement
- Historical validation
- Parameter tuning
- Documentation

## Key Decisions

1. **Deferral mechanism**: How to "wait" on a signal? (Recommend: Queue system with rechecks every hour)
2. **Category granularity**: How specific? (Recommend: Start with 5 major categories, expand later)
3. **Model complexity**: Statistical or ML? (Recommend: Start statistical, add ML if needed)
4. **Convergence threshold**: When is convergence "complete"? (Recommend: 90% of expected move)

## Notes

- **Complements existing strategies** - Makes them more capital-efficient
- **Not urgent** - System works without this, but leaves money on table
- **Data-driven** - Needs good historical data to build models
- **Iterate** - Start simple (category-based thresholds), add complexity

## Acceptance Criteria

- [ ] Convergence models for 5 major categories
- [ ] Entry timing optimizer integrated with trade planner
- [ ] Position deferral mechanism (WAIT action)
- [ ] Exit timing recommendations
- [ ] Backtest showing improved capital efficiency
- [ ] Tests passing
- [ ] Documentation

**Priority: Start after orderbook intelligence and market efficiency are complete**
