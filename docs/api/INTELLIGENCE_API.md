# Intelligence API Reference

Complete API reference for the Polymarket Intelligence Service.

## IntelligenceAPI

Main API for accessing market intelligence.

### Constructor

```python
from polytrader.data.intelligence import IntelligenceAPI, get_intelligence_api

# Create instance
api = IntelligenceAPI(database=None, cache=None)

# Or use global instance
api = get_intelligence_api()
```

### Methods

#### get_market_intelligence(market_id: str) -> Optional[MarketIntelligence]

Get complete intelligence for a specific market.

**Parameters:**
- `market_id` (str): Market ID

**Returns:**
- `MarketIntelligence` object or `None` if not available

**Example:**
```python
intel = api.get_market_intelligence("0x123...")
if intel:
    print(f"Quality score: {intel.quality_score}")
    print(f"Liquidity: ${intel.liquidity:,.0f}")
    print(f"Trend: {intel.price_trend.value}")
```

#### get_market_quality_score(market_id: str) -> Optional[MarketQualityScore]

Get detailed quality score for a market.

**Parameters:**
- `market_id` (str): Market ID

**Returns:**
- `MarketQualityScore` object or `None`

**Example:**
```python
quality = api.get_market_quality_score("0x123...")
if quality:
    print(f"Overall: {quality.quality_score:.2f}")
    print(f"Liquidity: {quality.liquidity_score:.2f}")
    print(f"Efficiency: {quality.efficiency_score:.2f}")
```

#### get_market_opportunities(market_id: str) -> list[TradingOpportunity]

Get trading opportunities for a specific market.

**Parameters:**
- `market_id` (str): Market ID

**Returns:**
- List of `TradingOpportunity` objects (empty if none)

**Example:**
```python
opportunities = api.get_market_opportunities("0x123...")
for opp in opportunities:
    print(f"{opp.type.value}: {opp.confidence:.2%} confidence")
    print(f"  Expected edge: {opp.expected_edge:.2%}")
    print(f"  Side: {opp.recommended_side}")
```

#### get_top_markets(criteria: str = "quality", limit: int = 50) -> list[str]

Get top markets ranked by criteria.

**Parameters:**
- `criteria` (str): Ranking criteria ("quality", "liquidity", "volume")
- `limit` (int): Maximum number of markets to return

**Returns:**
- List of market IDs

**Example:**
```python
# Get top quality markets
top_quality = api.get_top_markets("quality", limit=20)

# Get highest liquidity markets
top_liquidity = api.get_top_markets("liquidity", limit=20)

# Get highest volume markets
top_volume = api.get_top_markets("volume", limit=20)
```

#### search_markets(query: MarketQuery) -> list[str]

Search markets by multiple criteria.

**Parameters:**
- `query` (MarketQuery): Query parameters

**Returns:**
- List of matching market IDs

**Example:**
```python
from polytrader.data.intelligence.models import MarketQuery, PriceTrend

query = MarketQuery(
    categories=["Politics", "Economics"],
    min_quality_score=0.7,
    min_liquidity=50000,
    min_volume_24h=10000,
    max_spread=0.03,
    price_trend=PriceTrend.BULLISH,
    limit=50,
    offset=0
)

markets = api.search_markets(query)
print(f"Found {len(markets)} markets matching criteria")
```

#### get_all_opportunities(min_confidence: float = 0.5) -> list[TradingOpportunity]

Get all trading opportunities across all markets.

**Parameters:**
- `min_confidence` (float): Minimum confidence threshold (0-1)

**Returns:**
- List of `TradingOpportunity` objects, sorted by confidence

**Example:**
```python
# Get high-confidence opportunities
opportunities = api.get_all_opportunities(min_confidence=0.75)

for opp in opportunities[:10]:  # Top 10
    print(f"{opp.market_id}: {opp.type.value}")
    print(f"  Confidence: {opp.confidence:.2%}")
    print(f"  Edge: {opp.expected_edge:.2%}")
```

#### get_historical_resolutions(category: Optional[str] = None, limit: int = 100) -> list[dict]

Get historical resolved markets for calibration.

**Parameters:**
- `category` (str, optional): Filter by category
- `limit` (int): Maximum number of resolutions

**Returns:**
- List of dictionaries with resolution data

**Example:**
```python
# Get all resolutions
all_resolutions = api.get_historical_resolutions(limit=500)

# Get politics resolutions
politics = api.get_historical_resolutions(category="Politics", limit=100)

for res in politics:
    print(f"{res['question']}")
    print(f"  Resolved: {res['resolution_date']}")
    print(f"  Volume: ${res['volume_total']:,.0f}")
```

## Data Models

### MarketIntelligence

Complete intelligence for a market.

```python
@dataclass
class MarketIntelligence:
    market_id: str
    quality_score: float  # 0-1
    liquidity_score: float  # 0-1
    efficiency_score: float  # 0-1
    volatility: float  # Daily volatility
    spread: float  # Bid-ask spread
    volume_24h: float  # 24h volume ($)
    liquidity: float  # Total liquidity ($)
    price_trend: PriceTrend  # BULLISH/BEARISH/NEUTRAL
    last_updated: datetime
    opportunities: list[TradingOpportunity]
    risk_factors: list[str]
    structural_features: dict[str, Any]
    metadata: dict[str, Any]
```

### MarketQualityScore

Detailed quality score breakdown.

```python
@dataclass
class MarketQualityScore:
    market_id: str
    quality_score: float  # 0-1, overall
    liquidity_score: float  # 0-1
    efficiency_score: float  # 0-1
    volatility_score: float  # 0-1
    spread_score: float  # 0-1
    volume_score: float  # 0-1
    timestamp: datetime
    components: dict[str, float]  # Score breakdown
```

### TradingOpportunity

A detected trading opportunity.

```python
@dataclass
class TradingOpportunity:
    opportunity_id: str
    type: OpportunityType  # ARBITRAGE/MISPRICING/MOMENTUM/etc.
    market_id: str
    outcome_id: str
    confidence: float  # 0-1
    expected_edge: float  # Expected profit %
    recommended_side: str  # "buy" or "sell"
    current_price: float
    fair_value: Optional[float]
    reasons: list[str]  # Why this is an opportunity
    detected_at: datetime
    expires_at: Optional[datetime]
    metadata: dict[str, Any]
```

### MarketQuery

Query parameters for searching markets.

```python
@dataclass
class MarketQuery:
    categories: Optional[list[str]] = None
    min_quality_score: Optional[float] = None
    min_liquidity: Optional[float] = None
    min_volume_24h: Optional[float] = None
    max_spread: Optional[float] = None
    opportunity_types: Optional[list[OpportunityType]] = None
    price_trend: Optional[PriceTrend] = None
    max_time_to_close_hours: Optional[int] = None
    min_time_to_close_hours: Optional[int] = None
    limit: int = 100
    offset: int = 0
```

### Enums

#### OpportunityType

```python
class OpportunityType(str, Enum):
    ARBITRAGE = "arbitrage"
    MISPRICING = "mispricing"
    MOMENTUM = "momentum"
    MEAN_REVERSION = "mean_reversion"
    LIQUIDITY = "liquidity"
    VOLATILITY = "volatility"
```

#### PriceTrend

```python
class PriceTrend(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"
```

## Cache API

### Cache scope (multi-service deployment)

The **IntelligenceCache** is **process-local** (in-memory only). In a deployment with separate api, paper-trading, and polytrader-intelligence services:

- Only the **polytrader-intelligence** process fills the cache. That process sees warm cache and fast lookups.
- The **api** and **paper-trading** processes each have their own empty cache instance. Calls to `get_market_intelligence` and related methods in those processes **always miss cache** and fall back to the database. Response times there depend on DB latency.

See [INTELLIGENCE_SERVICE.md](INTELLIGENCE_SERVICE.md#cache-behavior-across-services) for full details.

### IntelligenceCache

Thread-safe in-memory cache.

```python
from polytrader.data.intelligence import get_intelligence_cache

cache = get_intelligence_cache()

# Get cache stats
stats = cache.get_stats()
print(stats)
# {
#   "intelligence_entries": 150,
#   "quality_score_entries": 150,
#   "opportunity_entries": 45,
#   "ranking_entries": 3,
#   "ttl_seconds": 300,
#   "max_markets": 5000
# }

# Clear cache
cache.clear()

# Invalidate specific market
cache.invalidate_market("market_id")
```

## Event Types

Intelligence service publishes these events:

### INTELLIGENCE_UPDATED

Published when market intelligence is updated.

```python
event.data = {
    "market_id": str,
    "quality_score": float,
    "opportunities": int,
}
```

### OPPORTUNITY_DETECTED

Published when a trading opportunity is detected.

```python
event.data = {
    "market_id": str,
    "opportunity_type": str,
    "confidence": float,
    "expected_edge": float,
}
```

### MARKET_QUALITY_CHANGED

Published when market quality changes significantly.

```python
event.data = {
    "market_id": str,
    "old_quality_score": float,
    "new_quality_score": float,
    "change": float,
}
```

### ANOMALY_DETECTED

Published when an anomaly is detected.

```python
event.data = {
    "market_id": str,
    "anomaly_type": str,
    "severity": str,  # "high", "medium", "low"
}
```

## Examples

### Complete Strategy Integration

```python
from polytrader.signals.polymarket.strategies import BaseStrategy, StrategyResult
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.core.models_polymarket import Signal, SignalSide

class IntelligenceBasedStrategy(BaseStrategy):
    name = "intelligence_based"
    version = "1.0.0"
    
    def analyze(self, market_data: MarketData, context: StrategyContext) -> StrategyResult:
        signals = []
        
        # Get intelligence
        intel = market_data.intelligence
        if not intel:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"reason": "no_intelligence"},
            )
        
        # Filter by quality
        if intel.quality_score < 0.6:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"quality_score": intel.quality_score},
                metadata={"reason": "low_quality"},
            )
        
        # Check opportunities
        for opp in intel.opportunities:
            if opp.confidence > 0.75 and opp.expected_edge > 0.03:
                # Create signal
                signal = Signal(
                    market_id=market_data.market.id,
                    outcome_id=opp.outcome_id,
                    side=SignalSide.BUY if opp.recommended_side == "buy" else SignalSide.SELL,
                    strength=opp.confidence,
                    source=self.name,
                    metadata={
                        "opportunity_type": opp.type.value,
                        "expected_edge": opp.expected_edge,
                        "reasons": opp.reasons,
                    },
                )
                signals.append(signal)
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=intel.quality_score,
            market_conditions={
                "quality_score": intel.quality_score,
                "price_trend": intel.price_trend.value,
                "volatility": intel.volatility,
            },
            metadata={
                "opportunities_found": len(intel.opportunities),
                "opportunities_used": len(signals),
            },
        )
```

### Market Screening

```python
from polytrader.data.intelligence import get_intelligence_api
from polytrader.data.intelligence.models import MarketQuery, PriceTrend

api = get_intelligence_api()

# Screen for high-quality bullish markets
query = MarketQuery(
    min_quality_score=0.75,
    min_liquidity=100000,
    price_trend=PriceTrend.BULLISH,
    limit=20
)

candidates = api.search_markets(query)

# Get detailed intelligence for each
for market_id in candidates:
    intel = api.get_market_intelligence(market_id)
    if intel:
        print(f"\n{market_id}")
        print(f"  Quality: {intel.quality_score:.2f}")
        print(f"  Liquidity: ${intel.liquidity:,.0f}")
        print(f"  Opportunities: {len(intel.opportunities)}")
        
        for opp in intel.opportunities:
            print(f"    - {opp.type.value}: {opp.confidence:.2%}")
```

### Historical Calibration

```python
from polytrader.data.intelligence import get_intelligence_api

api = get_intelligence_api()

# Get historical resolutions for calibration
resolutions = api.get_historical_resolutions(category="Politics", limit=200)

# Calculate win rates by confidence level
confidence_buckets = {
    "90-100%": {"wins": 0, "total": 0},
    "80-90%": {"wins": 0, "total": 0},
    "70-80%": {"wins": 0, "total": 0},
}

# Analyze historical accuracy
# (This is a placeholder - actual implementation would be more complex)
for res in resolutions:
    # Would need to match resolutions to historical predictions
    pass

print("Calibration analysis:")
for bucket, stats in confidence_buckets.items():
    if stats["total"] > 0:
        win_rate = stats["wins"] / stats["total"]
        print(f"  {bucket}: {win_rate:.1%} win rate ({stats['wins']}/{stats['total']})")
```
