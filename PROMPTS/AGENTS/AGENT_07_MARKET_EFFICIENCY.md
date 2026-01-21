# Agent 07: Market Efficiency Scoring

**Role**: Build system to identify inefficient markets and avoid bot-dominated markets  
**Priority**: 🔴 HIGH - Direct impact on strategy profitability  
**Estimated Effort**: 3-5 days

## Context

Research shows Polymarket has heavy arbitrage bot activity in certain markets (15-min Bitcoin, tight spreads, high volume). These are **efficiency traps** - impossible to profit against sophisticated bots. We need to **detect and avoid** these markets while **finding inefficient markets** where our edge matters.

## 📊 Historical Data Available

**IMPORTANT: Large backfill completed!**

You now have access to **190,000+ OHLCV bars** covering 11,000+ markets:
- **Timeframe**: 5-minute bars
- **Coverage**: January 17-19, 2026 (47+ hours)
- **Markets**: 11,043 markets with data
- **Quality**: Sufficient for efficiency analysis (spread behavior, price patterns)

**How to Access**:
1. **In Analysis**: Use `OHLCVBarRepository` to query historical bars
2. **In Strategies**: Data available via `market_data.ohlcv_data`
3. **For Backtests**: Automatically loaded by `BacktestEngine`

**See**: `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` for complete examples

**Use Cases for Efficiency Scoring**:
- Analyze spread stability over 47 hours
- Detect price reaction speed to events
- Identify mean-reverting vs trending patterns
- Measure volatility and trading patterns

## Your Mission

Build a market efficiency scoring system that routes capital to winnable markets and avoids bot-dominated efficiency traps.

## Deliverables

### 1. Market Efficiency Scorer (`src/polytrader/signals/polymarket/market_efficiency_scorer.py`)

**NEW COMPONENT:**

```python
class MarketEfficiencyScorer:
    """Score markets by efficiency to find real edges."""
    
    def calculate_efficiency_score(self, market: Market) -> EfficiencyScore:
        """
        Return score from 0.0 (highly inefficient) to 1.0 (perfectly efficient).
        
        EFFICIENT indicators (HIGH score - AVOID):
        1. Spread Analysis:
           - Bid-ask spread < 0.5% = efficient
           - Spread stable over time = arbitraged
           - Spread instantly tightens after widening = bots active
        
        2. Arbitrage Monitoring:
           - YES + NO price = $0.98 - $1.02 constantly = arbitraged
           - Never deviates outside this range = bot-controlled
           - Instant corrections when deviates = HFT present
        
        3. Trading Pattern Analysis:
           - Trades every few seconds = bot activity
           - Trade sizes clustering (e.g., exactly $100) = automated
           - Response time to news < 1 second = bots dominate
        
        4. Price Behavior:
           - No overreaction to news = efficient
           - Smooth price movements = well-arbitraged
           - Low volatility despite new information = bots absorbing
        
        INEFFICIENT indicators (LOW score - TARGET):
        1. Spread Analysis:
           - Bid-ask spread > 2% = inefficient
           - Spread volatility high = uncertainty/opportunity
           - Spread persists despite obvious mispricing = slow market
        
        2. Arbitrage Gaps:
           - YES + NO price deviates > $0.05 from $1.00
           - Deviations last > 5 minutes
           - Recurrent mispricing patterns
        
        3. Trading Pattern Analysis:
           - Irregular trade timing (human-like)
           - Variable trade sizes
           - Slow reaction to news (> 30 seconds)
        
        4. Price Behavior:
           - Overreaction to news (panic/euphoria)
           - Choppy price movements
           - Mean-reverting patterns
        """
    
    def detect_bot_activity(self, market: Market) -> BotActivityScore:
        """
        Score from 0.0 (no bots) to 1.0 (bot-dominated).
        
        Bot Signatures:
        1. Trade Timing:
           - Trades at exact intervals (e.g., every 10 seconds)
           - Instant response to orderbook changes (< 100ms)
           - 24/7 activity with no breaks
        
        2. Trade Sizes:
           - Clustering at round numbers ($50, $100, $500)
           - Identical sizes repeated (copy-bots)
           - Sizes correlating with liquidity (sophisticated)
        
        3. Execution Patterns:
           - Always at best bid/ask (never improves prices)
           - Split orders perfectly to avoid slippage
           - Simultaneous YES/NO orders (arbitrage)
        
        4. Wallet Analysis:
           - Wallet has >1000 trades = likely bot
           - Win rate 55%+ over 100+ trades = sophisticated bot
           - Trades in multiple markets simultaneously
        """
    
    def identify_market_regime(self, market: Market) -> MarketRegime:
        """
        Classify market into regimes:
        
        - BOT_DOMINATED: Avoid completely
        - EFFICIENT: Avoid unless exceptional edge
        - SEMI_EFFICIENT: Possible but difficult
        - INEFFICIENT: Target (our edge works here)
        - MANIPULATED: Avoid (whale control)
        """
    
    def recommend_market_priority(self, market: Market) -> float:
        """
        Priority score from 0.0 (avoid) to 1.0 (target heavily).
        
        Combines:
        - Efficiency score (prefer inefficient)
        - Bot activity (prefer low)
        - Liquidity tier (prefer MEDIUM/HIGH)
        - Time to close (prefer 6hrs-7days)
        - Category fit (prefer our strong categories)
        
        Output used to allocate capital across markets.
        """
```

### 2. Anti-Arbitrage Filter (`src/polytrader/signals/polymarket/anti_arbitrage_filter.py`)

**NEW COMPONENT:**

```python
class AntiArbitrageFilter:
    """Detect and filter out arbitrage-dominated markets."""
    
    def is_arbitrage_dominated(self, market: Market) -> bool:
        """
        Quick check: Should we completely skip this market?
        
        RED FLAGS:
        - Spread < 0.3% consistently
        - YES + NO = $0.99-$1.01 for last 10 minutes
        - Volume > $500k (attracts HFT)
        - Category = "crypto" AND time_to_close < 1 hour
        - > 50 trades in last 5 minutes
        
        Return True = skip market immediately
        """
    
    def calculate_arbitrage_persistence(self, market: Market) -> float:
        """
        How long do arbitrage opportunities last?
        
        - < 1 second = HFT dominated
        - 1-10 seconds = Fast bots present
        - 10-60 seconds = Moderate competition
        - > 60 seconds = Opportunity for us
        """
    
    def detect_cross_market_arbitrage(self, market: Market) -> bool:
        """
        Is this market being arbitraged against Kalshi/Predictit?
        
        Check:
        - Similar market exists on other platform
        - Prices track within 2%
        - Instant corrections when diverge
        
        If yes, avoid (capital flows between platforms).
        """
```

### 3. Integration with Market Filter

**ENHANCE EXISTING**: `src/polytrader/signals/polymarket/market_filter.py`

Add new filtering parameters:

```python
def filter_markets(
    self,
    # ... existing parameters ...
    max_efficiency_score: Optional[float] = None,  # NEW: Skip if too efficient
    max_bot_activity: Optional[float] = None,      # NEW: Skip if bot-dominated
    preferred_regime: Optional[MarketRegime] = None, # NEW: Target specific regimes
    filter_arbitrage_markets: bool = True,         # NEW: Auto-skip arbitrage
) -> list[Market]:
```

### 4. Market Regime Dashboard

**NEW MONITORING TOOL**: `src/polytrader/observability/market_regime_monitor.py`

```python
class MarketRegimeMonitor:
    """Monitor and log market regime changes."""
    
    def log_market_regimes(self, markets: list[Market]):
        """
        Log distribution:
        - 30% BOT_DOMINATED (avoid)
        - 20% EFFICIENT (avoid)
        - 25% SEMI_EFFICIENT (selective)
        - 20% INEFFICIENT (target)
        - 5% MANIPULATED (avoid)
        """
    
    def detect_regime_changes(self, market_id: str) -> Optional[RegimeChange]:
        """
        Alert when market shifts:
        - INEFFICIENT -> EFFICIENT (bots arrived, exit positions)
        - EFFICIENT -> INEFFICIENT (bots left, opportunity)
        """
```

## Technical Specifications

### Data Models

```python
@dataclass
class EfficiencyScore:
    market_id: str
    timestamp: datetime
    
    # Overall scores
    efficiency_score: float  # 0.0 (inefficient) to 1.0 (efficient)
    bot_activity_score: float  # 0.0 (no bots) to 1.0 (dominated)
    
    # Component scores
    spread_efficiency: float
    arbitrage_tightness: float
    trading_pattern_score: float
    price_efficiency: float
    
    # Regime classification
    regime: MarketRegime
    priority: float  # 0.0 (avoid) to 1.0 (target)
    
    # Reasoning
    efficiency_reasons: list[str]  # Why efficient/inefficient
    bot_indicators: list[str]      # Evidence of bot activity
    recommendations: list[str]     # What to do

@dataclass
class BotActivityScore:
    score: float  # 0.0 to 1.0
    confidence: float
    
    # Evidence
    timing_score: float
    size_score: float
    execution_score: float
    wallet_score: float
    
    # Bot types detected
    arbitrage_bots: bool
    hft_bots: bool
    copy_bots: bool
    market_making_bots: bool

class MarketRegime(str, Enum):
    BOT_DOMINATED = "bot_dominated"      # Avoid
    EFFICIENT = "efficient"               # Avoid unless exceptional
    SEMI_EFFICIENT = "semi_efficient"     # Selective
    INEFFICIENT = "inefficient"           # Target
    MANIPULATED = "manipulated"           # Avoid
```

### Performance Requirements

- **Efficiency calculation**: < 200ms per market
- **Update frequency**: Every 5 minutes (not real-time, relatively slow-moving)
- **Storage**: Store efficiency scores in database for trend analysis

## Testing Requirements

### Unit Tests
- Efficiency score calculations
- Bot detection logic
- Regime classification

### Integration Tests
- Filter markets by efficiency
- Avoid arbitrage-dominated markets
- Priority scoring

### Validation
- **Manually verify** bot detection on known bot-dominated markets
- **Backtest**: Do we avoid unprofitable markets?
- **Live test**: Are filtered markets actually more profitable?

## Success Metrics

- **Avoidance**: Filter out 30-40% of markets (efficiency traps)
- **Targeting**: Concentrate 70% of capital in top 20% markets by priority
- **Performance**: Strategies perform 20%+ better on INEFFICIENT vs EFFICIENT markets
- **Bot Detection**: 90%+ accuracy on known bot-dominated markets

## Key Decisions

1. **Efficiency threshold**: What score = "too efficient"? (Recommend: > 0.7)
2. **Bot threshold**: What score = "bot-dominated"? (Recommend: > 0.6)
3. **Update frequency**: Real-time or periodic? (Recommend: Every 5 minutes, not time-sensitive)
4. **Regime stability**: How quickly can regimes change? (Recommend: Require 15 min confirmation)

## Implementation Priority

**Phase 1 (Day 1-2)**: Core efficiency scoring
- Spread analysis
- Arbitrage monitoring  
- Basic bot detection

**Phase 2 (Day 3)**: Integration
- Add to market filter
- Connect to trade planner

**Phase 3 (Day 4-5)**: Monitoring & validation
- Regime dashboard
- Backtesting
- Refinement

## Notes

- **This is defensive** - Prevents losing to bots on their turf
- **Complements orderbook intelligence** - Efficiency score tells us WHERE to use orderbook signals
- **Quick wins possible** - Even simple heuristics help (spread < 0.3% = avoid)
- **Iterate based on data** - Refine thresholds as we learn

## Acceptance Criteria

- [ ] EfficiencyScorer calculating scores for all markets
- [ ] AntiArbitrageFilter detecting bot-dominated markets
- [ ] Market filter using efficiency scores
- [ ] Regime monitoring dashboard
- [ ] Tests passing
- [ ] Validation showing improved capital allocation

**Priority: Can start in parallel with orderbook intelligence**
