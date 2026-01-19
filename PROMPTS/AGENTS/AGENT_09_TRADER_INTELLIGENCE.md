# Agent 09: Trader Intelligence & Smart Money Tracking

**Role**: Track and learn from successful traders (optional enhancement)  
**Priority**: 🟢 LOW - Nice to have, not critical  
**Estimated Effort**: 5-7 days

## Context

Some Polymarket traders consistently outperform. These "informed traders" have better information, better models, or better discipline. We can learn from their behavior **without copying** them (which would be slow and expensive due to slippage). Use trader intelligence as **one signal among many**, not as a primary strategy.

## Your Mission

Build a trader intelligence system that identifies successful traders and incorporates their behavior as a supplementary signal in our trading framework.

## Deliverables

### 1. Trader Tracker (`src/polytrader/intelligence/trader_tracker.py`)

**NEW COMPONENT:**

```python
class TraderTracker:
    """Track and analyze trader performance over time."""
    
    def identify_informed_traders(self, min_trades: int = 100) -> list[InformedTrader]:
        """
        Find consistently successful traders.
        
        Criteria:
        1. Track Record:
           - Win rate > 55% over 100+ trades
           - Positive ROI over 6+ months
           - Consistent across market categories
        
        2. Timing Skill:
           - Enters positions early (before consensus shifts)
           - Exits near optimal times
           - Low regret (doesn't reverse positions quickly)
        
        3. Sophistication:
           - Diverse market portfolio
           - Appropriate position sizing
           - Not pure arbitrage (requires insight)
        
        4. Persistence:
           - Performance holds over time
           - Not a lucky streak (statistical validation)
        
        Exclude:
        - Pure arbitrage bots (no edge insight)
        - One-category specialists (might be insiders)
        - Wash traders (manipulators)
        """
    
    def track_trader_positions(self, trader_address: str) -> TraderProfile:
        """
        Monitor specific trader's current positions.
        
        Track:
        - Active positions (which markets, which side)
        - Position sizes (relative to trader's typical size)
        - Entry times (how early did they enter?)
        - Conviction level (position size as % of portfolio)
        """
    
    def detect_smart_money_flow(self, market: Market) -> SmartMoneySignal:
        """
        Are informed traders accumulating or distributing?
        
        Look for:
        - Multiple informed traders taking same side
        - Large positions relative to their typical size (conviction)
        - Timing: Entering before price moves
        - Consensus: 3+ informed traders agree
        
        Return: Bullish/Neutral/Bearish signal with confidence
        """
    
    def calculate_trader_quality_score(self, trader_address: str) -> float:
        """
        Score from 0.0 (noise trader) to 1.0 (elite).
        
        Components:
        - Historical win rate (40%)
        - ROI / Sharpe ratio (30%)
        - Timing skill (20%)
        - Consistency (10%)
        """
```

### 2. Trader Signal Generator (`src/polytrader/signals/polymarket/strategies/trader_signal_strategy.py`)

**NEW STRATEGY (LOW PRIORITY):**

```python
class TraderSignalStrategy(BaseStrategy):
    """
    Generate signals based on informed trader behavior.
    
    NOT for copying - too slow, high slippage.
    Use as CONFIRMATION signal for other strategies.
    
    Signal Logic:
    - If 3+ informed traders bet YES + our fundamentals agree = stronger signal
    - If informed traders exit suddenly = caution/exit signal  
    - If only novice traders active = market might be inefficient (good for us)
    - If informed traders disagree = high uncertainty (reduce size)
    
    Edge Requirements:
    - Must have independent edge (don't rely solely on trader tracking)
    - Trader signal is confirmation, not primary driver
    - Use for position sizing, not entry/exit decisions alone
    """
    
    def generate_signal(self, market: Market, context: StrategyContext) -> Optional[Signal]:
        smart_money = self.tracker.detect_smart_money_flow(market)
        
        if smart_money.confidence < 0.7:
            return None  # Not enough conviction from informed traders
        
        # Generate signal but with modest strength
        # This will be combined with other strategies in signal aggregation
        return Signal(
            market_id=market.id,
            direction=smart_money.direction,
            strength=0.3,  # Deliberately weak - just confirmation
            confidence=smart_money.confidence,
            source="trader_signal",
            reasoning=f"{smart_money.trader_count} informed traders {smart_money.direction}"
        )
```

### 3. Contrarian Indicator

**Use trader behavior contrarian-wise:**

```python
class NoiseTraderFader:
    """Fade crowd when mostly noise traders active."""
    
    def detect_noise_trader_frenzy(self, market: Market) -> bool:
        """
        Is this market being dominated by novice traders?
        
        Signs:
        - High volume but no informed traders present
        - Large price swings with no fundamental news
        - Emotional market (sports, politics near election)
        - Social media hype
        
        If yes: Potential contrarian opportunity
        """
    
    def generate_contrarian_signal(self, market: Market) -> Optional[Signal]:
        """
        When noise traders push price too far, fade them.
        
        Example:
        - Noise traders panic-sell on minor news -> BUY
        - Noise traders euphoric after win streak -> SELL
        """
```

### 4. Trader Analytics Dashboard

**MONITORING TOOL:**

```python
class TraderAnalyticsDashboard:
    """Monitor trader intelligence metrics."""
    
    def get_top_traders(self, limit: int = 50) -> list[TraderProfile]:
        """List of best traders by quality score."""
    
    def get_trader_consensus(self, market: Market) -> TraderConsensus:
        """
        What are informed traders doing in this market?
        
        Return:
        - Bullish count: N traders betting YES
        - Bearish count: M traders betting NO
        - Consensus strength: How aligned are they?
        - Position sizes: Average conviction
        """
    
    def track_trader_performance(self) -> dict[str, TraderMetrics]:
        """
        Monitor how our tracked traders are performing.
        
        Metrics:
        - Recent win rate (last 30 days)
        - ROI trend (improving or declining?)
        - Active markets count
        - Quality score trend
        """
```

## Technical Specifications

### Data Models

```python
@dataclass
class InformedTrader:
    address: str
    quality_score: float  # 0.0 to 1.0
    
    # Performance
    total_trades: int
    win_rate: float
    roi: float
    sharpe_ratio: float
    
    # Behavior
    avg_position_size: Decimal
    typical_hold_time: timedelta
    favorite_categories: list[str]
    
    # Timing skill
    early_mover_rate: float  # % of times entered before price moved
    regret_rate: float  # % of positions reversed within 24h
    
    # Persistence
    first_trade: datetime
    consistency_score: float

@dataclass
class SmartMoneySignal:
    market_id: str
    direction: str  # "BULLISH", "BEARISH", "NEUTRAL"
    confidence: float
    
    # Evidence
    trader_count: int  # How many informed traders
    avg_position_size: Decimal
    avg_quality_score: float
    timing: str  # "EARLY", "ON_TIME", "LATE"
    
    # Details
    trader_addresses: list[str]
    reasoning: str

@dataclass
class TraderConsensus:
    bullish_count: int
    bearish_count: int
    neutral_count: int
    consensus_strength: float  # 0.0 (split) to 1.0 (unanimous)
    avg_conviction: float
```

### Data Requirements

Need to track:
- Trader addresses and their trades (from blockchain/API)
- Historical positions and outcomes
- Position entry/exit times
- P&L per trader per trade

This data may require:
- Polymarket API (trade history by wallet)
- Blockchain analysis (on-chain positions)
- Database storage (historical trader records)

## Implementation Notes

### Privacy & Ethics
- This is **public blockchain data** - all trades are visible
- No insider information - just pattern recognition
- Don't doxx traders or share addresses publicly
- Use for internal analysis only

### Performance Requirements
- Trader tracking runs **offline** (daily batch job, not real-time)
- Signal generation can be real-time (lookup from precomputed data)
- Storage: Efficient indexing by trader address and market

## Testing Requirements

### Validation
```python
def test_informed_trader_identification():
    """Can we correctly identify known successful traders?"""
    
def test_smart_money_signal_accuracy():
    """Do smart money signals correlate with future returns?"""
    
def test_contrarian_opportunities():
    """Do noise trader frenzies create profitable fade opportunities?"""
```

### Backtest
- Historical trader data (if available)
- Compare trader signal strategy vs baseline
- Measure alpha contribution

## Success Metrics

- **Trader Identification**: Quality score > 0.7 predicts future win rate > 55%
- **Signal Quality**: Smart money signals have IC > 0.10
- **Alpha Contribution**: Trader signals improve composite strategy Sharpe by 5-10%
- **False Positives**: < 20% of "informed traders" are actually just lucky

## Key Decisions

1. **Minimum trade count**: How many trades before we trust trader quality? (Recommend: 100)
2. **Update frequency**: How often to recalculate trader scores? (Recommend: Daily)
3. **Trader count**: How many to track? (Recommend: Top 100 by quality score)
4. **Signal weight**: How much weight in aggregation? (Recommend: 10-15%, not primary)

## Implementation Priority

**Phase 1 (Optional - Day 1-2)**: Data collection
- Fetch trader history from API/blockchain
- Store in database with efficient indexing

**Phase 2 (Day 3-4)**: Trader analysis
- Calculate quality scores
- Identify informed traders
- Build trader profiles

**Phase 3 (Day 5-6)**: Signal generation
- Smart money detector
- Integration with signal aggregation
- Contrarian indicator

**Phase 4 (Day 7)**: Monitoring & validation
- Analytics dashboard
- Backtesting
- Refinement

## Notes

- **This is optional** - System works fine without this
- **Don't over-rely** - Trader signals are confirmation, not primary edge
- **Avoid copying** - Too slow, high slippage, legal concerns
- **Use defensively** - More valuable for detecting when informed traders LEAVE a market
- **Start simple** - Basic quality metrics, add sophistication later

## Acceptance Criteria

- [ ] Trader tracking database
- [ ] Quality score calculation
- [ ] Smart money signal generation
- [ ] Integration with signal aggregation (low weight)
- [ ] Analytics dashboard
- [ ] Tests passing
- [ ] Backtest (if data available)

**Priority: Implement only if time permits after higher priority items**

---

## Summary

This is **lowest priority** of the 4 agent prompts:
1. 🔴 **Order Book Intelligence** - Start immediately (biggest gap)
2. 🔴 **Market Efficiency** - Start in parallel (quick wins)
3. 🟡 **Time Decay** - After 1-2 complete (nice enhancement)
4. 🟢 **Trader Intelligence** - Optional (if time permits)

Focus on Order Book and Market Efficiency first!
