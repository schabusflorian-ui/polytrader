# Cross-Platform Arbitrage Detection Research

## Executive Summary

Cross-platform arbitrage in prediction markets involves exploiting price discrepancies for the same or equivalent events across different platforms (Polymarket, Kalshi, Manifold, PredictIt). Research shows this is a significant opportunity with an estimated **$40 million in arbitrage profits** generated between April 2024 and 2025. However, execution requires sophisticated market matching, real-time price feeds, and careful cost accounting.

## Market Landscape

### Active Platforms

1. **Polymarket** - Largest crypto-based prediction market (USDC on Polygon)
2. **Kalshi** - CFTC-regulated, USD-based, strong US presence
3. **Manifold** - Lower friction, play-money and real-money markets
4. **PredictIt** - Political markets, academic/research focus
5. **Hedgehog Markets** - DeFi-native prediction markets

### Existing Arbitrage Tools

- **PolyTracker.pro** - Offers arbitrage detection between Polymarket and Kalshi with whale tracking
- **ArbBets / EventArb** - Automated cross-platform arbitrage tools
- **Polysights** - "Arbitrage/trading indicators help identify mispricing opportunities"
- **Polyfactual** - Building arbitrage bots comparing Polymarket with Kalshi

## How Arbitrage Works

### Basic Mechanism

For the same event with YES/NO outcomes:
- Platform A: YES @ 0.45, NO @ 0.60 (sum = 1.05, arbitrage opportunity)
- Platform B: YES @ 0.52, NO @ 0.53 (sum = 1.05, arbitrage opportunity)

**Cross-platform arbitrage:**
- Buy YES on Platform A @ 0.45
- Buy NO on Platform B @ 0.53
- Total cost: $0.98 → Guaranteed payout: $1.00 → Profit: $0.02 (2%)

### Types of Arbitrage

1. **Direct Arbitrage**: Same event, identical outcomes across platforms
2. **Synthetic Arbitrage**: Create synthetic positions (YES on A + NO on B)
3. **Triangular Arbitrage**: Exploit price relationships across 3+ related markets
4. **Multi-hop Arbitrage**: Across multiple chains/platforms (rare due to complexity)
5. **Time-Based Arbitrage**: Same event, different resolution dates

## Technical Implementation

### Core Components

#### 1. Market Matching Engine

**Challenge**: Different platforms use different naming conventions, outcome structures, and resolution criteria.

**Solution**:
```python
@dataclass
class MarketMatch:
    polymarket_market_id: str
    platform: str  # "kalshi", "manifold", "predictit"
    platform_market_id: str
    event_description: str
    match_confidence: float  # 0-1, how confident the match is
    resolution_criteria_aligned: bool
    outcome_mapping: Dict[str, str]  # polymarket_outcome → platform_outcome
    last_verified: datetime

class MarketMatcher:
    """Match equivalent markets across platforms."""
    
    def match_markets(
        self,
        polymarket_market: Market,
        platforms: List[str]
    ) -> List[MarketMatch]:
        """Find equivalent markets on other platforms.
        
        Matching strategies:
        1. Exact title matching (with normalization)
        2. NLP semantic similarity
        3. Entity extraction (names, dates, events)
        4. Manual verification database
        5. Community-verified mappings
        """
```

#### 2. Real-Time Price Feed Aggregator

**Requirements**:
- Sub-second latency for price updates
- WebSocket connections where available
- Fallback to REST API polling (< 5 second intervals)
- Handle rate limits and connection failures gracefully

**Implementation**:
```python
class PriceAggregator:
    """Aggregate prices from multiple platforms in real-time."""
    
    async def get_prices(
        self,
        market_match: MarketMatch
    ) -> Dict[str, PriceFeed]:
        """Get current prices for matched markets.
        
        Returns:
        {
            "polymarket": PriceFeed(bid=0.45, ask=0.46, timestamp=...),
            "kalshi": PriceFeed(bid=0.52, ask=0.53, timestamp=...)
        }
        """
        
    async def stream_prices(
        self,
        market_matches: List[MarketMatch],
        callback: Callable
    ):
        """Stream price updates for all matched markets."""
```

#### 3. Arbitrage Opportunity Calculator

**Must account for**:
- Trading fees (vary by platform: 0% to 2%)
- Gas fees (for blockchain platforms)
- Slippage (market impact of trade size)
- Withdrawal fees and minimum amounts
- Time value of capital (locked until resolution)
- Cross-chain bridge costs (if moving between chains)
- Execution risk (partial fills, price movement during execution)

**Implementation**:
```python
@dataclass
class ArbitrageOpportunity:
    opportunity_id: str
    detected_at: datetime
    
    # Markets involved
    market_matches: List[MarketMatch]
    
    # Prices
    polymarket_price: Decimal
    other_platform: str
    other_price: Decimal
    price_differential: Decimal  # Absolute difference
    
    # Profitability
    gross_profit_pct: float  # Before costs
    net_profit_pct: float  # After all costs
    min_trade_size_usd: Decimal  # Minimum size for positive profit
    max_trade_size_usd: Decimal  # Maximum before slippage kills it
    
    # Costs
    estimated_fees: Dict[str, Decimal]  # fee_type → amount
    estimated_slippage: Decimal
    estimated_gas_cost: Decimal
    
    # Risk
    execution_risk: str  # "low", "medium", "high"
    resolution_risk: str  # Risk of different resolutions
    capital_lock_days: int  # Days until resolution
    
    # Metadata
    confidence: float  # 0-1, confidence in opportunity
    expires_at: datetime  # When opportunity likely gone

class ArbitrageCalculator:
    """Calculate arbitrage opportunities accounting for all costs."""
    
    def calculate_opportunity(
        self,
        market_match: MarketMatch,
        prices: Dict[str, PriceFeed]
    ) -> Optional[ArbitrageOpportunity]:
        """Calculate if arbitrage exists after all costs."""
        
    def estimate_optimal_size(
        self,
        opportunity: ArbitrageOpportunity,
        capital_available: Decimal
    ) -> Decimal:
        """Calculate optimal trade size given liquidity and costs."""
```

#### 4. Platform API Clients

**Polymarket**:
- REST API for market data, orderbook, trades
- CLOB API for order placement
- No official arbitrage-blocking mechanisms

**Kalshi**:
- REST API with authentication
- Rate limits: Varies by tier
- Higher fees (~1.2% vs Polymarket's ~0%)
- More regulated, KYC required

**Implementation Pattern**:
```python
class PlatformClient(ABC):
    """Abstract base for platform clients."""
    
    @abstractmethod
    async def get_market_price(self, market_id: str) -> PriceFeed:
        """Get current bid/ask for market."""
    
    @abstractmethod
    async def get_orderbook(self, market_id: str) -> Orderbook:
        """Get full orderbook depth."""
    
    @abstractmethod
    async def place_order(self, order: Order) -> OrderResult:
        """Place an order on the platform."""
    
    @abstractmethod
    async def get_fees(self, trade_size: Decimal) -> FeeEstimate:
        """Estimate fees for trade."""

class KalshiClient(PlatformClient):
    """Kalshi API client."""
    # Implementation...

class PolymarketClient(PlatformClient):
    """Polymarket API client."""
    # Implementation...
```

### Advanced Techniques

#### Graph Neural Networks for Multi-Platform Arbitrage

Research shows GNNs can model arbitrage as graph problems:
- **Nodes**: Markets/outcomes on different platforms
- **Edges**: Possible trades (weighted by price, fees, liquidity)
- **Goal**: Find negative-cost cycles (arbitrage loops)

**Advantages**:
- Can find complex multi-hop arbitrage (A→B→C→A)
- Generalizes to new market types
- Fast computation (<100ms for large graphs)

**Implementation Consideration**:
```python
class ArbitrageGraphAnalyzer:
    """Use graph analysis to find arbitrage cycles."""
    
    def build_arbitrage_graph(
        self,
        market_matches: List[MarketMatch],
        prices: Dict[str, Dict[str, PriceFeed]]
    ) -> nx.DiGraph:
        """Build directed graph of possible trades.
        
        Edge weight = -log(price) so that negative cycles = arbitrage
        """
        
    def find_arbitrage_cycles(
        self,
        graph: nx.DiGraph
    ) -> List[ArbitrageCycle]:
        """Find all profitable cycles using Bellman-Ford."""
```

## Data Requirements

### Market Data Schema

```sql
CREATE TABLE cross_platform_markets (
    id UUID PRIMARY KEY,
    polymarket_market_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    platform_market_id TEXT NOT NULL,
    
    match_confidence FLOAT,
    resolution_criteria_aligned BOOLEAN,
    outcome_mapping JSONB,
    
    verified_by TEXT,  -- "algorithm", "manual", "community"
    verified_at TIMESTAMPTZ,
    
    is_active BOOLEAN DEFAULT true,
    notes TEXT
);

CREATE TABLE arbitrage_opportunities (
    id UUID PRIMARY KEY,
    detected_at TIMESTAMPTZ NOT NULL,
    expired_at TIMESTAMPTZ,
    
    polymarket_market_id TEXT NOT NULL,
    other_platform TEXT NOT NULL,
    other_market_id TEXT NOT NULL,
    
    polymarket_price NUMERIC NOT NULL,
    other_price NUMERIC NOT NULL,
    price_differential NUMERIC NOT NULL,
    
    gross_profit_pct FLOAT,
    net_profit_pct FLOAT,
    min_trade_size NUMERIC,
    max_trade_size NUMERIC,
    
    estimated_costs JSONB,  -- Breakdown of all costs
    
    execution_risk TEXT,
    resolution_risk TEXT,
    capital_lock_days INTEGER,
    
    was_executed BOOLEAN DEFAULT false,
    executed_at TIMESTAMPTZ,
    realized_profit NUMERIC,
    
    metadata JSONB
);

CREATE INDEX idx_arbitrage_opps_active ON arbitrage_opportunities(detected_at DESC)
    WHERE expired_at IS NULL AND was_executed = false;
```

### Price Feed Schema

```sql
CREATE TABLE cross_platform_prices (
    id UUID PRIMARY KEY,
    timestamp TIMESTAMPTZ NOT NULL,
    
    platform TEXT NOT NULL,
    market_id TEXT NOT NULL,
    outcome_id TEXT,
    
    bid_price NUMERIC,
    ask_price NUMERIC,
    mid_price NUMERIC,
    
    bid_size NUMERIC,
    ask_size NUMERIC,
    
    last_trade_price NUMERIC,
    volume_24h NUMERIC,
    
    metadata JSONB
);

-- Hypertable for time-series queries
SELECT create_hypertable('cross_platform_prices', 'timestamp');
CREATE INDEX idx_prices_platform_market ON cross_platform_prices(platform, market_id, timestamp DESC);
```

## Execution Strategies

### 1. Manual Notification
- Detect opportunity
- Alert trader via UI/Telegram/Discord
- Trader manually executes on both platforms
- **Pros**: Simple, low risk
- **Cons**: Slow, opportunities may disappear

### 2. Semi-Automated
- Detect opportunity
- Calculate optimal sizing
- Prepare orders but require manual approval
- Execute simultaneously after approval
- **Pros**: Faster, still safe
- **Cons**: Requires trader availability

### 3. Fully Automated
- Detect opportunity
- Validate profitability
- Execute simultaneously on both platforms
- Monitor fills and adjust
- **Pros**: Fastest, captures fleeting opportunities
- **Cons**: Complex, regulatory risk, execution risk

### Execution Workflow

```python
class ArbitrageExecutor:
    """Execute arbitrage trades across platforms."""
    
    async def execute_arbitrage(
        self,
        opportunity: ArbitrageOpportunity,
        trade_size: Decimal,
        mode: str = "semi_automated"
    ) -> ExecutionResult:
        """Execute arbitrage trade.
        
        Steps:
        1. Verify opportunity still exists (prices haven't moved)
        2. Calculate precise trade sizes for each platform
        3. Place orders simultaneously (or as close as possible)
        4. Monitor fills
        5. Handle partial fills or failures
        6. Record outcome for analysis
        """
        
    async def monitor_execution(
        self,
        execution_id: str
    ) -> ExecutionStatus:
        """Monitor ongoing arbitrage execution."""
```

## Risks & Challenges

### Execution Risks

1. **Price Movement**: Prices change between detection and execution
   - **Mitigation**: Sub-second execution, limit orders, price staleness checks

2. **Partial Fills**: Only one side of arbitrage fills
   - **Mitigation**: Immediate cancellation, hedge on spot market

3. **Slippage**: Larger orders move prices
   - **Mitigation**: Size optimization, split orders, limit orders

4. **Failed Transactions**: Network issues, insufficient gas, etc.
   - **Mitigation**: Retry logic, transaction monitoring, fallback plans

### Market Risks

1. **Resolution Divergence**: Platforms resolve differently
   - **Mitigation**: Only trade markets with clear, objective criteria
   - Verify resolution source alignment
   - Avoid subjective or ambiguous markets

2. **Capital Lock**: Funds locked until resolution
   - **Mitigation**: Factor time value into calculations
   - Prefer shorter-duration markets
   - Portfolio allocation limits

3. **Platform Risk**: Platform insolvency, hack, regulation
   - **Mitigation**: Diversify across platforms
   - Limit exposure per platform
   - Insurance where available

### Operational Risks

1. **API Rate Limits**: Hit rate limits during critical moments
   - **Mitigation**: Multiple API keys, tiered access, request queuing

2. **Latency**: Network delays cause missed opportunities
   - **Mitigation**: Co-location, fast connections, WebSockets

3. **Costs**: Fees eat profits
   - **Mitigation**: Accurate cost models, minimum profit thresholds

### Regulatory Risks

1. **Multi-Jurisdiction**: Different platforms = different regulations
   - **Mitigation**: Legal review, KYC compliance, jurisdictional restrictions

2. **Market Manipulation**: Could be seen as manipulation
   - **Mitigation**: Legitimate arbitrage, no spoofing, transparent

## Performance Metrics

### Opportunity Metrics
- Opportunities detected per day
- Average profit per opportunity (gross & net)
- Opportunity duration (time until price converges)
- Capture rate (% of detected opportunities executed)

### Execution Metrics
- Time from detection to execution
- Fill rate (% of intended size filled)
- Slippage vs. estimated
- Execution success rate

### Profitability Metrics
- Total profit (gross & net)
- Sharpe ratio
- Win rate
- Average return per trade
- ROI annualized (accounting for capital lock)

## API Endpoints

```python
# Detection
GET /api/arbitrage/opportunities
  → Current arbitrage opportunities

GET /api/arbitrage/opportunities/{id}
  → Details of specific opportunity

GET /api/arbitrage/history
  → Historical opportunities and outcomes

# Execution
POST /api/arbitrage/execute
  → Execute arbitrage (semi-automated)

GET /api/arbitrage/executions/{id}
  → Execution status

# Analysis
GET /api/arbitrage/performance
  → Performance metrics

GET /api/arbitrage/market-matches
  → Verified cross-platform market matches

POST /api/arbitrage/market-matches/verify
  → Submit market match for verification
```

## Implementation Priorities

### Phase 1: Detection (2-3 weeks)
- [ ] Kalshi API client
- [ ] Basic market matching (manual verification)
- [ ] Price aggregator
- [ ] Arbitrage calculator
- [ ] Opportunity alerting (UI + notifications)

### Phase 2: Enhanced Detection (2-3 weeks)
- [ ] Automated market matching (NLP-based)
- [ ] More platforms (Manifold, PredictIt)
- [ ] Historical opportunity analysis
- [ ] Cost model refinement
- [ ] Performance tracking

### Phase 3: Execution (3-4 weeks)
- [ ] Semi-automated execution
- [ ] Order placement on multiple platforms
- [ ] Fill monitoring
- [ ] Partial fill handling
- [ ] Execution analytics

### Phase 4: Optimization (Ongoing)
- [ ] Fully automated execution
- [ ] GNN-based multi-hop detection
- [ ] Machine learning for opportunity scoring
- [ ] Latency optimization
- [ ] Advanced risk management

## Competitive Analysis

**Existing Tools**:
- **PolyTracker.pro**: Has arbitrage detection, but limited details on sophistication
- **ArbBets/EventArb**: Automated tools, likely proprietary algorithms
- **Most builders**: Focus on single platform, ignore cross-platform opportunities

**Our Advantage**:
- Integrate with existing intelligence (whale tracking, insider detection)
- Combine arbitrage signals with other strategies
- Sophisticated cost modeling
- Open to multiple platforms (not just Kalshi)
- Academic research-backed (GNN, graph algorithms)

## Cost-Benefit Analysis

**Development Cost**: 8-12 weeks engineering time
**Infrastructure Cost**: ~$500/month (API keys, servers, data storage)
**Opportunity Size**: $40M market (per research), aiming for 1-5% capture = $400K-$2M/year
**Risk-Adjusted Return**: Medium-high (relatively low risk compared to directional trading)

**ROI**: If capturing even 0.1% of market ($40K/year), ROI is positive given low marginal cost after development.

## References

1. Cross-chain arbitrage research: [arxiv.org/abs/2501.17335](https://arxiv.org/abs/2501.17335)
2. Multi-hop arbitrage: [arxiv.org/abs/2511.17527](https://arxiv.org/abs/2511.17527)
3. GNN for triangular arbitrage: [arxiv.org/abs/2502.03194](https://arxiv.org/abs/2502.03194)
4. $40M arbitrage market: [panewslab.com](https://www.panewslab.com/en/articles/4053e837-eec0-4606-b72b-7ad03ba01a83)
5. Polymtrade 55K+ resolved markets: [polymark.et/product/polymtrade](https://polymark.et/product/polymtrade)
6. Reddit: User-built arbitrage bot: [reddit.com/r/algotrading](https://www.reddit.com/r/algotrading/comments/1qebxud/i_built_a_bot_to_automate_riskfree_arbitrage/)

## Conclusion

Cross-platform arbitrage detection represents a high-value, medium-complexity opportunity. It leverages our existing infrastructure while providing a relatively low-risk profit stream. The key challenges are market matching accuracy and execution speed. Starting with Polymarket-Kalshi pairs offers the highest immediate value due to liquidity and clear API access.

**Recommendation**: Implement Phase 1 (Detection) as **P1 priority** after core risk management features are complete.
