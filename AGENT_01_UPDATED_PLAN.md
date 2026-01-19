# Agent 01 (Value Hunter) - Updated Implementation Plan

**Date**: 2026-01-17  
**Status**: Data acquisition in progress, strategy adaptation required

---

## Situation Assessment

### ✅ **What We Have**
- **272 markets** in database (36% over target)
- **405 outcomes** with complete data
- **Real-time data collection** active (50 markets)
- **Market metadata** complete (category, volume, liquidity, etc.)

### ❌ **Critical Gap**
- **ZERO resolved markets** (need 100+ for probability calibration)
- **ZERO historical OHLCV** (but collecting now via WebSocket)

### ⏳ **In Progress**
- Real-time price/orderbook collection for 50 current markets
- OHLCV bars being created every 5 minutes
- Building historical dataset progressively

---

## Adapted Strategy: 3-Phase Approach

### **Phase 1: OHLCV-Based Strategies (Weeks 1-12)**

**Focus**: Implement strategies that DON'T require resolved markets

#### 1. **Trend Following Strategy**
- **Data Needed**: OHLCV bars only ✅ (collecting)
- **Logic**: Follow price momentum, enter on breakouts
- **No calibration required**: Based on price action
- **Timeline**: Implement in 1-2 weeks (after sufficient OHLCV data)

```python
class TrendFollowingStrategy(TradingStrategy):
    """
    Follow market momentum without probability calibration.
    
    Signals:
    - BUY: Price > MA(20) and increasing volume
    - SELL: Price < MA(20) and decreasing volume
    """
    
    def generate_signals(self, market: MarketData) -> list[Signal]:
        # Calculate moving averages
        ma_20 = market.ohlcv[-20:].close.mean()
        current_price = market.ohlcv[-1].close
        
        # Volume trend
        volume_increasing = market.ohlcv[-5:].volume.mean() > market.ohlcv[-20:-5].volume.mean()
        
        if current_price > ma_20 and volume_increasing:
            return [Signal(
                market_id=market.id,
                outcome_id=market.outcomes[0].id,  # Yes outcome
                direction="BUY",
                confidence=0.6,
                reason="Price above MA20 with increasing volume"
            )]
        
        return []
```

#### 2. **Mean Reversion Strategy**
- **Data Needed**: OHLCV bars only ✅
- **Logic**: Buy oversold, sell overbought (RSI-based)
- **Timeline**: Implement in 1-2 weeks

#### 3. **Volume Spike Strategy**
- **Data Needed**: OHLCV bars + market metadata ✅
- **Logic**: Enter on unusual volume + price movement
- **Timeline**: Implement in 1-2 weeks

---

### **Phase 2: Hybrid Strategies (Weeks 4-24)**

**Focus**: Build resolution database while trading

#### 1. **Resolution Tracker**
- Monitor current markets
- Record outcomes as they resolve
- Build historical database organically
- **Target**: 50 resolutions by Week 12, 100+ by Week 24

```python
# Add to ingestion service
class ResolutionTracker:
    """Track market resolutions for future calibration."""
    
    async def monitor_resolutions(self):
        """Check for newly resolved markets."""
        markets = self.market_repo.list_open()
        
        for market in markets:
            if market.status == MarketStatus.RESOLVED and not market.tracked:
                # Record resolution
                self.record_resolution(market)
                
                # Update calibration data
                self.update_calibration_database(market)
```

#### 2. **Simple Probability Calibration** (After 50+ resolutions)
- Use accumulated resolution data
- Basic category-level calibration
- Gradually introduce value-based filters

---

### **Phase 3: Full Value Strategies (Week 24+)**

**Focus**: Implement full value-based suite with robust calibration

#### 1. **Clear Win Detection** (Requires 100+ resolutions)
- Identify systematic mispricings
- Category-specific calibration
- High-confidence value bets

#### 2. **Value Research** (Requires 100+ resolutions)
- Deep dive on specific markets
- Fundamental analysis + probability estimation
- Long-term value positions

#### 3. **Sharp Betting** (Requires 500+ resolutions)
- Sophisticated probability models
- Multi-factor calibration
- Market-making strategies

---

## Implementation Priority (Next 2 Weeks)

### **Week 1: OHLCV Strategy Foundation**

**Day 1-2**: Data Infrastructure
- ✅ Verify real-time collection working
- ✅ Create OHLCV data access layer
- ✅ Build MarketData construction logic

**Day 3-4**: Trend Following
- Implement MA-based trend detection
- Add volume confirmation
- Create signal generation logic

**Day 5-6**: Mean Reversion
- Implement RSI calculation
- Add overbought/oversold logic
- Create entry/exit rules

**Day 7**: Testing & Integration
- Unit tests for each strategy
- Integration with execution layer
- Paper trading setup

---

### **Week 2: Enhanced Strategies & Monitoring**

**Day 8-9**: Volume Spike Strategy
- Unusual volume detection
- Price movement confirmation
- Signal filtering

**Day 10-11**: Resolution Tracking
- Implement resolution monitor
- Database schema for resolutions
- Automated tracking service

**Day 12-13**: Risk Management
- Position sizing (Kelly criterion)
- Portfolio limits
- Risk per trade calculation

**Day 14**: Deployment
- Deploy strategies to production
- Monitor performance
- Begin resolution data collection

---

## Success Metrics (3-Month Targets)

### **Performance Metrics**
- Sharpe Ratio > 1.0
- Win Rate > 52%
- Max Drawdown < 20%
- ROI > 15%

### **Data Metrics**
- OHLCV Bars: 50,000+ (from real-time collection)
- Resolutions Tracked: 50+ markets
- Markets Monitored: 50+ active

### **Operational Metrics**
- Strategy Uptime: >99%
- Signal Generation: <5 second latency
- Risk Compliance: 100%

---

## Fallback Plans

### If Real-Time Collection Fails
- **Alternative**: Use polling (REST API every 5 minutes)
- **Script**: `scripts/poll_market_prices.py` (to be created)
- **Tradeoff**: Higher latency, more API calls

### If Resolution Data Too Slow
- **Alternative**: External data sources
  - Polymarket historical data (if available)
  - Community datasets
  - Manual tracking of high-interest markets

### If Strategies Underperform
- **Alternative**: Focus on simpler arbitrage
  - Cross-outcome arbitrage (sum of outcomes != 1.0)
  - Cross-platform arbitrage (if other platforms available)
  - Market-making in illiquid markets

---

## Key Learnings & Constraints

### **Design for Available Data**
- ✅ Don't wait for perfect data - work with what exists
- ✅ Build data collection in parallel with strategy implementation
- ✅ Start simple, add sophistication as data accumulates

### **Resolution Data is Critical but Not Blocking**
- Can implement 70% of planned strategies without resolutions
- Use real-time collection to build dataset organically
- Pivot to OHLCV-based strategies in the meantime

### **Timeline is Longer Than Expected**
- Original plan: 1-2 weeks to full implementation
- Revised plan: 12-24 weeks to full value-based strategies
- Interim: OHLCV strategies provide value while building data

---

## Questions for Other Agents

### For Data Engineering Agent:
1. ✅ Can you ensure real-time collection continues running?
2. ✅ Can you add resolution tracking to market discovery service?
3. ⏳ Can you build a script to check for newly resolved markets daily?

### For Risk Management Agent:
1. How to handle position sizing without historical win rate data?
2. Should we use more conservative Kelly fractions initially?
3. What portfolio limits make sense with limited backtesting?

### For Execution Agent:
1. Can we implement paper trading mode first?
2. How to handle slippage without historical trade data?
3. Order execution latency expectations?

---

## Next Steps (Immediate)

1. **Monitor Real-Time Collection** (Data Engineering)
   - Verify OHLCV bars being created
   - Check for errors/gaps
   - Ensure continuous operation

2. **Build Data Access Layer** (Agent 01 - Today)
   - MarketData class construction
   - OHLCV data loading utilities
   - Market filtering logic

3. **Implement Trend Following** (Agent 01 - Tomorrow)
   - MA calculation
   - Signal generation
   - Basic backtesting (once data available)

4. **Setup Resolution Tracking** (Data Engineering + Agent 01)
   - Add to market discovery service
   - Daily check for newly resolved markets
   - Build resolution database schema

---

**Status**: Ready to implement Phase 1 strategies  
**Blocker Removed**: Adapted approach doesn't require resolved markets  
**Timeline**: 2 weeks to first deployable strategies

---

**Last Updated**: 2026-01-17  
**Next Review**: After 1 week of OHLCV data collection
