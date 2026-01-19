# Agent 06: Order Book Intelligence

**Role**: Build order book analysis system to extract microstructure alpha  
**Priority**: 🔴 CRITICAL - Biggest gap vs professional trading operations  
**Estimated Effort**: 1-2 weeks

## Context

Research shows most Polymarket bots rely on arbitrage or LLM predictions. Few exploit **order book microstructure** - this is our edge. Order book imbalances, depth analysis, and flow detection provide microsecond-level signals that news-based strategies miss.

## Your Mission

Implement a comprehensive order book intelligence system that captures market microstructure signals.

## Deliverables

### 1. Order Book Data Ingestion (`src/polytrader/data/ingestion/orderbook_ingestion.py`)

**Already exists but needs enhancement:**
- ✅ Current: Basic orderbook snapshot storage
- 🔴 Add: Continuous orderbook streaming via WebSocket
- 🔴 Add: Orderbook diff tracking (what changed vs previous snapshot)
- 🔴 Add: Trade execution events (executed orders, not just book state)
- 🔴 Add: Time-series storage optimized for microstructure analysis

**Key Requirements:**
- Real-time orderbook updates (< 100ms latency)
- Store bid/ask depth at multiple price levels (not just top-of-book)
- Track order additions, modifications, cancellations
- Link executed trades to previous orderbook state

### 2. Order Book Analyzer (`src/polytrader/signals/polymarket/orderbook_analyzer.py`)

**NEW COMPONENT - Core deliverable:**

```python
class OrderbookAnalyzer:
    """Extract alpha from order book microstructure."""
    
    def analyze_order_book(self, market_id: str) -> OrderbookSignals:
        """
        Calculate microstructure features:
        
        1. Spread Analysis:
           - Bid-ask spread (absolute and %)
           - Effective spread (based on recent trades)
           - Spread volatility
        
        2. Depth Analysis:
           - Total bid depth vs ask depth (imbalance ratio)
           - Depth at specific price levels (support/resistance)
           - Order size distribution
        
        3. Order Flow:
           - Buy pressure (executed buys / total volume)
           - Sell pressure (executed sells / total volume)
           - Net flow direction
           - Flow momentum (accelerating vs decelerating)
        
        4. Large Order Detection:
           - Orders > $1,000 (whale watching)
           - Order clustering at specific prices
           - Icebergs (hidden liquidity)
        
        5. Price Impact Estimation:
           - Expected slippage for different order sizes
           - Market depth curve
           - Liquidity cost function
        """
    
    def detect_informed_trading(self, market_id: str) -> InformedTradingScore:
        """
        Identify smart money activity:
        
        Indicators:
        - Large orders that DON'T move price much (absorbing liquidity)
        - Consistent directional flow over 5-15 minutes
        - Orders placed ahead of price moves (predictive)
        - Low regret (orders not quickly reversed)
        
        Return score: 0.0 (retail noise) to 1.0 (informed trader)
        """
    
    def calculate_orderbook_pressure(self, market_id: str) -> float:
        """
        Net pressure score from -1.0 (extreme sell) to +1.0 (extreme buy).
        
        Combines:
        - Bid/ask depth imbalance (weighted by distance from mid)
        - Recent trade flow direction
        - Order arrival rate (bids vs asks)
        - Large order positioning
        """
```

### 3. Order Flow Strategy (`src/polytrader/signals/polymarket/strategies/orderflow_strategy.py`)

**NEW STRATEGY - Trading logic:**

```python
class OrderFlowStrategy(BaseStrategy):
    """
    Trade based on order book imbalances and informed flow.
    
    Entry Signals:
    - Strong bid depth (3x+ ask depth) + positive flow = BUY
    - Strong ask depth (3x+ bid depth) + negative flow = SELL
    - Large informed orders accumulating = follow direction
    - Spread widening after move = fade (reversal)
    
    Edge Requirements:
    - Order book imbalance > 2:1
    - Informed trading score > 0.6
    - Adequate liquidity (HIGH tier only)
    - Time to close: 2-24 hours (not too short, not too long)
    
    Exit Signals:
    - Imbalance neutralizes
    - Large opposing flow detected
    - Target profit reached (1-3%)
    - Stop loss (0.5-1%)
    """
    
    preferences = StrategyPreferences(
        categories_preferred=["crypto", "sports"],  # High-frequency markets
        market_types_preferred=[MarketType.BINARY],
        min_liquidity=Decimal("50000"),  # HIGH tier only
        min_time_to_close_hours=2,
        max_time_to_close_hours=24,
    )
```

### 4. Integration with Existing Systems

**Connect to:**
- Signal Engine: Add orderbook signals to signal generation
- Market Filter: Prioritize markets with good orderbook quality
- Kelly Engine: Adjust sizing based on orderbook depth
- Execution: Use orderbook data for optimal order placement

## Technical Specifications

### Data Models

```python
@dataclass
class OrderbookSnapshot:
    market_id: str
    timestamp: datetime
    bids: list[tuple[Decimal, Decimal]]  # [(price, size), ...]
    asks: list[tuple[Decimal, Decimal]]
    bid_depth: Decimal  # Total bid liquidity
    ask_depth: Decimal  # Total ask liquidity
    spread: Decimal
    mid_price: Decimal

@dataclass
class OrderbookSignals:
    market_id: str
    timestamp: datetime
    
    # Spread metrics
    spread_pct: float
    spread_percentile: float  # vs historical
    
    # Depth metrics
    imbalance_ratio: float  # bid_depth / ask_depth
    total_depth: Decimal
    depth_concentration: float  # Gini coefficient
    
    # Flow metrics
    buy_pressure: float  # 0.0 to 1.0
    sell_pressure: float
    net_flow: float  # -1.0 to 1.0
    flow_momentum: float
    
    # Informed trading
    informed_score: float  # 0.0 to 1.0
    large_order_count: int
    whale_direction: Optional[str]  # "BUY", "SELL", None
    
    # Price impact
    slippage_100: Decimal  # Expected slippage for $100
    slippage_1000: Decimal  # Expected slippage for $1000
    
    # Signal
    signal_strength: float  # -1.0 to 1.0
    confidence: float  # 0.0 to 1.0
```

### Performance Requirements

- **Latency**: < 100ms from orderbook update to signal generation
- **Update Frequency**: Every orderbook change or every 1 second (whichever is slower)
- **Storage**: Efficient time-series storage (TimescaleDB hypertables)
- **Memory**: Keep last 1000 orderbook snapshots in memory per active market

## Testing Requirements

### Unit Tests
- Orderbook signal calculations (imbalance, pressure, informed score)
- Edge cases (empty orderbook, single order, wide spread)
- Performance tests (can process 100 orderbooks/second?)

### Integration Tests
- Real orderbook data ingestion
- Signal generation end-to-end
- Strategy execution with orderbook signals

### Backtest
- Historical orderbook data (if available)
- Compare orderflow strategy vs baseline strategies
- Measure alpha contribution

## Success Metrics

- **Signal Quality**: Information Coefficient > 0.15 (orderbook signals vs future returns)
- **Latency**: < 100ms signal generation
- **Coverage**: Working on 50+ active markets simultaneously
- **Alpha**: OrderFlow strategy Sharpe > 1.5 in backtest

## Resources

### Existing Code to Leverage
- `src/polytrader/data/polymarket/websocket_client.py` - WebSocket connection already exists
- `src/polytrader/data/ingestion/orderbook_ingestion.py` - Basic orderbook storage
- `src/polytrader/signals/polymarket/strategies/base_strategy.py` - Strategy framework
- `src/polytrader/risk/polymarket/kelly/liquidity_analyzer.py` - Some liquidity analysis

### External References
- Polymarket CLOB API docs: https://docs.polymarket.com/
- py-clob-client: https://github.com/Polymarket/py-clob-client
- Order book analysis research: "High-Frequency Trading and Market Microstructure" literature

## Key Decisions to Make

1. **Orderbook depth levels**: How many price levels to track? (Recommend: 10 levels)
2. **Update frequency**: Real-time or batched? (Recommend: Real-time for HIGH tier, batched for others)
3. **Historical storage**: How long to keep orderbook history? (Recommend: 7 days detailed, 90 days aggregated)
4. **Informed trader threshold**: What constitutes "informed"? (Recommend: Start with simple heuristics, refine over time)

## Notes

- **Don't over-optimize for speed** - 100ms latency is fine (we're not competing with HFT firms)
- **Start simple** - Get basic imbalance signals working first, add complexity later
- **Focus on HIGH tier markets** - Better orderbook quality, more depth
- **This is a genuine edge** - Most Polymarket bots don't do this

## Acceptance Criteria

- [ ] Orderbook data streaming from WebSocket
- [ ] OrderbookAnalyzer calculating all key signals
- [ ] OrderFlowStrategy generating trades based on orderbook
- [ ] Integration with existing signal engine
- [ ] Tests passing (unit + integration)
- [ ] Documentation complete
- [ ] Backtest showing positive alpha

**Priority: Start immediately after liquidity tiers complete**
