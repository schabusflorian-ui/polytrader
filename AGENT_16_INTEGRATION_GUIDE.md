---

# Agent 16: Alternative Data - Integration Guide

## 🎉 DEPLOYED & READY FOR USE ✅

**Status**: Alternative data system is now deployed with SQLite and accessible to all agents!  
**Database**: Tables created in polytrader.db  
**Service**: `AlternativeDataService` ready for strategy agents  
**Signals**: `AlternativeDataSignalGenerator` ready for signal fusion

---

## 🗄️ Database Deployment

### ✅ Tables Created

```sql
-- Verify deployment
SELECT name FROM sqlite_master 
WHERE type='table' AND (name LIKE '%news%' OR name LIKE '%sentiment%' OR name LIKE '%cross_platform%');
```

**Created Tables**:
- ✅ `news_events` - News articles with sentiment analysis
- ✅ `social_sentiment` - Reddit/Twitter posts with engagement
- ✅ `cross_platform_markets` - Market matching across platforms
- ✅ `cross_platform_prices` - Cross-platform price tracking

**Created Views**:
- ✅ `sentiment_summary` - Aggregated sentiment by market/hour
- ✅ `news_impact_summary` - News impact by market/source
- ✅ `trending_markets` - Markets ranked by mention velocity
- ✅ `arbitrage_opportunities` - Cross-platform price differentials

---

## 🔌 How Other Agents Can Use Alternative Data

### Quick Start for Any Agent

```python
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

# Initialize service (singleton - reuses instance)
alt_data = get_alternative_data_service()

# Check market sentiment
sentiment = alt_data.get_combined_sentiment(market_id, hours=24)
print(f"Sentiment: {sentiment['combined_sentiment']:+.2f}")
print(f"Confidence: {sentiment['confidence']:.2%}")

# Check for breaking news
if alt_data.has_breaking_news(market_id, hours=6):
    print("⚠️  Breaking news detected!")

# Check if trending
is_trending, score = alt_data.is_trending(market_id)
if is_trending:
    print(f"📈 Trending! Score: {score:.1f}")
```

---

## 📊 Integration Points

### 1. Strategy Agents (Signal Generation)

**File**: Any strategy agent in `src/polytrader/signals/`

```python
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

class MyStrategyAgent:
    def __init__(self):
        self.alt_data = get_alternative_data_service()
    
    def generate_signal(self, market):
        # Get sentiment signal strength
        sentiment_strength = self.alt_data.generate_sentiment_signal_strength(
            market.id, 
            hours=24
        )
        
        # Incorporate into your strategy
        if sentiment_strength > 0.5:
            return self.create_buy_signal(market, strength=sentiment_strength)
        elif sentiment_strength < -0.5:
            return self.create_sell_signal(market, strength=abs(sentiment_strength))
```

**Use Cases**:
- Boost signal strength with positive sentiment
- Filter out markets with conflicting sentiment
- React quickly to breaking news
- Identify momentum from trending markets

### 2. Signal Fusion

**File**: `src/polytrader/signals/polymarket/signal_generator.py`

```python
from polytrader.signals.polymarket.alternative_data_signals import AlternativeDataSignalGenerator

class UnifiedSignalGenerator:
    def __init__(self):
        self.alt_data_generator = AlternativeDataSignalGenerator()
        # ... other signal generators
    
    def generate_all_signals(self, market):
        signals = []
        
        # Get alternative data signals
        alt_signals = self.alt_data_generator.generate_all_signals(market)
        signals.extend(alt_signals)
        
        # ... get signals from other sources
        
        # Combine and rank
        return self.rank_and_filter_signals(signals)
```

**Signal Types Available**:
- **Sentiment Signals**: From combined news + social sentiment
- **Breaking News Signals**: High-priority, time-sensitive
- **Trending Signals**: From social media momentum
- **Arbitrage Signals**: Cross-platform price differentials

### 3. Risk Management

**File**: `src/polytrader/risk/`

```python
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

class RiskManager:
    def __init__(self):
        self.alt_data = get_alternative_data_service()
    
    def should_trade_market(self, market_id):
        # Check for conflicting signals
        should_avoid, reason = self.alt_data.should_avoid_market(market_id)
        if should_avoid:
            return False, f"Alternative data risk: {reason}"
        
        # Check for breaking news (higher volatility)
        if self.alt_data.has_breaking_news(market_id, hours=6):
            # Increase position size limits or avoid
            return False, "Breaking news volatility"
        
        return True, "OK"
```

**Risk Indicators**:
- Conflicting sentiment (news vs social)
- Unconfirmed breaking news
- Extreme trending activity
- No alternative data available

### 4. Market Analysis

**File**: `src/polytrader/analytics/`

```python
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

# Screen for high-conviction opportunities
alt_data = get_alternative_data_service()

for market in active_markets:
    sentiment = alt_data.get_combined_sentiment(market.id, hours=24)
    
    # High conviction = strong sentiment + high confidence
    conviction = abs(sentiment['combined_sentiment']) * sentiment['confidence']
    
    if conviction > 0.7:
        print(f"High conviction opportunity: {market.question}")
        print(f"  Sentiment: {sentiment['combined_sentiment']:+.2f}")
        print(f"  Confidence: {sentiment['confidence']:.2%}")
```

---

## 🎯 Available Methods

### AlternativeDataService

```python
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service
alt_data = get_alternative_data_service()
```

#### News Methods
- `get_market_news_sentiment(market_id, hours=24)` - Aggregated news sentiment
- `has_breaking_news(market_id, hours=6)` - Check for breaking news

#### Social Methods
- `get_market_social_sentiment(market_id, hours=24)` - Social sentiment + engagement
- `is_trending(market_id)` - Check if market is trending

#### Combined Methods
- `get_combined_sentiment(market_id, hours=24)` - Weighted news + social
- `generate_sentiment_signal_strength(market_id, hours=24)` - Signal strength (-1 to +1)
- `should_avoid_market(market_id)` - Risk check

#### Cross-Platform Methods
- `get_arbitrage_opportunities(min_differential=0.05, limit=10)` - Find arbitrage
- `has_cross_platform_match(market_id)` - Check for price comparison

### AlternativeDataSignalGenerator

```python
from polytrader.signals.polymarket.alternative_data_signals import AlternativeDataSignalGenerator
signal_gen = AlternativeDataSignalGenerator()
```

#### Signal Generation
- `generate_sentiment_signal(market)` - From combined sentiment
- `generate_breaking_news_signal(market)` - From breaking news
- `generate_trending_signal(market)` - From trending activity
- `generate_arbitrage_signal(market)` - From cross-platform prices
- `generate_all_signals(market)` - All applicable signals

---

## 📝 Usage Examples

### Example 1: Add to Existing Signal Generator

```python
# In src/polytrader/signals/polymarket/signal_generator.py

from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

class PolymarketSignalGenerator:
    def __init__(self):
        # ... existing initialization
        self.alt_data = get_alternative_data_service()
    
    def generate_trend_signal(self, market, ohlcv_data):
        # ... existing trend analysis
        
        # ENHANCEMENT: Boost with alternative data
        sentiment_strength = self.alt_data.generate_sentiment_signal_strength(
            market.id, 
            hours=24
        )
        
        # If sentiment aligns with technical trend, boost strength
        if (signal.direction == "BUY" and sentiment_strength > 0.3) or \
           (signal.direction == "SELL" and sentiment_strength < -0.3):
            signal.strength *= 1.2  # 20% boost
            signal.metadata['sentiment_boost'] = True
            signal.metadata['sentiment_strength'] = sentiment_strength
        
        return signal
```

### Example 2: Add to Strategy Selector

```python
# In src/polytrader/signals/polymarket/strategy_selector.py

from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

class StrategySelector:
    def __init__(self):
        # ... existing initialization
        self.alt_data = get_alternative_data_service()
    
    def select_strategy(self, market, market_intelligence):
        # ... existing strategy selection logic
        
        # ENHANCEMENT: Consider alternative data
        if self.alt_data.has_breaking_news(market.id, hours=6):
            # Breaking news - prefer momentum strategy
            return "momentum_strategy"
        
        is_trending, _ = self.alt_data.is_trending(market.id)
        if is_trending:
            # Trending - prefer trend-following strategy
            return "trend_following_strategy"
        
        # ... rest of selection logic
```

### Example 3: Add to Factor Calculator

```python
# In src/polytrader/analytics/factors/factor_calculator.py

from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

class FactorCalculator:
    def __init__(self):
        # ... existing initialization
        self.alt_data = get_alternative_data_service()
    
    def calculate_sentiment_factor(self, market_id):
        """New factor based on alternative data."""
        sentiment = self.alt_data.get_combined_sentiment(market_id, hours=24)
        
        return {
            'sentiment_score': sentiment['combined_sentiment'],
            'sentiment_confidence': sentiment['confidence'],
            'data_coverage': (sentiment['news_count'] + sentiment['social_count']) / 50,
            'breaking_news_flag': 1 if sentiment['has_breaking_news'] else 0,
            'trending_flag': 1 if sentiment['is_trending'] else 0,
        }
```

---

## 🔄 Data Flow

```
Alternative Data Collection (Agent 16)
    ↓
Database Tables (news_events, social_sentiment, etc.)
    ↓
AlternativeDataService (unified accessor)
    ↓
┌────────────────┬─────────────────┬────────────────┐
│  Strategy      │  Signal Fusion  │  Risk Mgmt     │
│  Agents        │                 │                │
└────────────────┴─────────────────┴────────────────┘
    ↓                   ↓                  ↓
Trading Decisions   Combined Signals   Risk Filters
```

---

## 📈 Performance Impact

### Query Performance
- All queries use indexed columns (market_id, timestamp)
- Views pre-aggregate data for fast access
- Service caches database instance (singleton)

### Memory Impact
- Service is lightweight (~1MB)
- Database queries return only necessary data
- No heavy in-memory caching

### Recommendation
- Use `get_alternative_data_service()` (singleton) instead of creating new instances
- Call methods only when needed (not every tick)
- Cache results if querying same market multiple times

---

## 🧪 Testing Your Integration

```python
# Test that alternative data is accessible
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

alt_data = get_alternative_data_service()

# Test with a market (will return empty data if no data collected yet)
test_market_id = "your_market_id"

print("Testing alternative data access:")
print(f"  Sentiment: {alt_data.get_combined_sentiment(test_market_id)}")
print(f"  Breaking news: {alt_data.has_breaking_news(test_market_id)}")
print(f"  Trending: {alt_data.is_trending(test_market_id)}")
print("✓ Alternative data service is accessible!")
```

---

## 📚 Additional Resources

- **Service Implementation**: `src/polytrader/data/alternative/alternative_data_service.py`
- **Signal Generator**: `src/polytrader/signals/polymarket/alternative_data_signals.py`
- **Usage Examples**: `examples/alternative_data_usage_examples.py`
- **Database Schema**: `migrations/025_*.sql` and `migrations/026_*.sql`

---

## ⚡ Quick Reference Card

```python
# Get service
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service
alt_data = get_alternative_data_service()

# Most common operations
sentiment = alt_data.get_combined_sentiment(market_id, hours=24)
signal_strength = alt_data.generate_sentiment_signal_strength(market_id, hours=24)
has_breaking = alt_data.has_breaking_news(market_id, hours=6)
is_trending, score = alt_data.is_trending(market_id)
should_avoid, reason = alt_data.should_avoid_market(market_id)
arb_opps = alt_data.get_arbitrage_opportunities(min_differential=0.05)

# Generate signals
from polytrader.signals.polymarket.alternative_data_signals import AlternativeDataSignalGenerator
signal_gen = AlternativeDataSignalGenerator()
signals = signal_gen.generate_all_signals(market)
```

---

## ✅ Integration Checklist

- [x] Database tables created
- [x] Service implemented and accessible
- [x] Signal generator ready
- [x] Usage examples provided
- [x] Integration points documented
- [ ] Add to your strategy agent (copy examples above)
- [ ] Add to signal fusion (if using unified signals)
- [ ] Add to risk management (optional)
- [ ] Test with your markets
- [ ] Monitor performance

---

**Status**: ✅ **READY FOR USE**

Alternative data is now fully deployed and accessible to all system components. Strategy agents, signal fusion, and risk management can immediately start using the service!

For questions or issues, see:
- `AGENT_16_FINAL_STATUS.md`
- `AGENT_16_QUICK_START.md`
- `examples/alternative_data_usage_examples.py`

🚀 Happy trading with alternative data!
