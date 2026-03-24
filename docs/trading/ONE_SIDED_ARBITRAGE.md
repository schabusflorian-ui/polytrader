# One-Sided Arbitrage Strategy

## 🎯 Strategy Overview

Since Kalshi is not accessible for trading from your location, but we can still get their data, we'll use a **one-sided arbitrage** approach:

### Traditional Arbitrage (Not Possible)
```
Kalshi: Buy at 60¢  } Lock in both sides
Polymarket: Sell at 65¢  } → Guaranteed 5¢ profit
```
❌ **Problem:** Can't trade on Kalshi

### One-Sided Arbitrage (Your Strategy)
```
Kalshi: Shows 65¢    } Price signal
Polymarket: Shows 45¢  } → Trade opportunity
→ Buy on Polymarket at 45¢
→ Sell when it converges toward 65¢
```
✅ **Advantage:** Use Kalshi as price discovery / signal

## 🧠 Core Concept

**Key Insight:** When two liquid markets price the same event differently, one is likely mispriced.

### Assumptions:
1. Kalshi and Polymarket are both rational markets
2. Large price discrepancies suggest information asymmetry
3. Prices tend to converge over time
4. Kalshi's US user base may have different information

### Edge:
- Use cross-platform data as trading signal
- Kalshi prices inform Polymarket trades
- Capture value from price discrepancies

## 📈 Strategy Implementation

### Phase 1: Monitor & Detect
```python
# Continuously monitor matched markets
for market_match in matched_markets:
    kalshi_price = get_kalshi_price(market_match.kalshi_ticker)
    polymarket_price = get_polymarket_price(market_match.polymarket_id)
    
    spread = abs(kalshi_price - polymarket_price)
    
    if spread > threshold:
        signal = generate_trading_signal(kalshi_price, polymarket_price)
```

### Phase 2: Generate Signals
```python
def generate_trading_signal(kalshi_price, polymarket_price):
    """
    If Kalshi > Polymarket: BUY Polymarket (it's underpriced)
    If Polymarket > Kalshi: SELL Polymarket (it's overpriced)
    """
    
    spread = kalshi_price - polymarket_price
    
    # Require minimum spread to overcome fees + risk
    MIN_SPREAD = 0.05  # 5 cents minimum
    
    if spread > MIN_SPREAD:
        return {
            'action': 'BUY',
            'platform': 'polymarket',
            'reason': 'Polymarket underpriced vs Kalshi',
            'edge': spread
        }
    elif spread < -MIN_SPREAD:
        return {
            'action': 'SELL',
            'platform': 'polymarket',
            'reason': 'Polymarket overpriced vs Kalshi',
            'edge': abs(spread)
        }
    
    return None  # No signal
```

### Phase 3: Execute (Polymarket Only)
```python
if signal and signal['edge'] > MIN_EDGE:
    # Execute on Polymarket only
    if signal['action'] == 'BUY':
        place_polymarket_order(
            market_id=market_match.polymarket_id,
            side='BUY',
            price=polymarket_price,
            size=calculate_position_size(signal['edge'])
        )
```

### Phase 4: Exit Strategy
```python
# Monitor position
while position_open:
    current_spread = check_current_spread()
    
    # Exit when:
    # 1. Spread converges (target hit)
    # 2. Spread widens more (stop loss)
    # 3. Time-based exit (event approaching)
    
    if should_exit(current_spread, time_remaining):
        close_position()
```

## ⚠️ Risk Considerations

### This is NOT Risk-Free
Unlike traditional arbitrage, one-sided arbitrage carries risks:

1. **Market Risk**
   - Polymarket could be right, Kalshi wrong
   - Both could move against you
   - Event outcome uncertainty

2. **Liquidity Risk**
   - Can't exit Polymarket position easily
   - Slippage on large orders
   - Low volume in some markets

3. **Information Risk**
   - Kalshi users may have superior information
   - Geographic information asymmetry
   - Time zone differences in news flow

4. **Timing Risk**
   - Prices may not converge before event
   - Could converge in wrong direction
   - Event resolution uncertainty

### Risk Management Required

```python
# Position sizing based on confidence
def calculate_position_size(edge, confidence):
    base_size = account_balance * 0.02  # 2% risk per trade
    
    # Adjust for edge size
    edge_multiplier = min(edge / 0.10, 2.0)  # Max 2x for large edges
    
    # Adjust for confidence
    confidence_score = calculate_confidence(
        spread_size=edge,
        market_liquidity=get_liquidity(),
        time_to_event=get_time_remaining(),
        historical_correlation=get_correlation()
    )
    
    return base_size * edge_multiplier * confidence_score
```

## 📊 Data Sources

### Kalshi Data (via DeltaBase)
Since you can't access Kalshi API directly:

```bash
# Option 1: DeltaBase CSV Downloads (Free)
# Download latest Kalshi data from: https://www.deltabase.tech
# Update frequency: Daily
# Coverage: Last 7 days (free tier)

# Option 2: DeltaBase BigQuery (Free tier)
# Real-time queries against historical data
# SQL access to full dataset

# Option 3: DeltaBase API (Paid)
# Real-time API access
# Full historical coverage
# Best for production trading
```

### Polymarket Data (Direct)
```python
# You already have this working!
polymarket_client.get_market_data()
polymarket_client.get_orderbook()
```

## 🔄 Workflow

### Daily Process
```
1. Morning:
   - Download latest Kalshi data from DeltaBase
   - Update cross_platform_markets table
   - Recalculate correlations

2. Throughout Day:
   - Monitor Polymarket real-time
   - Compare to latest Kalshi data
   - Generate trading signals
   - Execute on Polymarket

3. Evening:
   - Review positions
   - Check for event updates
   - Update strategy parameters
   - Prepare for next day
```

### Real-Time Process (If DeltaBase API)
```
1. Stream both platforms:
   - Kalshi via DeltaBase API
   - Polymarket via direct API

2. Calculate spreads continuously

3. Execute immediately when signal appears

4. Manage positions actively
```

## 📈 Expected Performance

### Realistic Expectations

**Win Rate:** 55-65%
- Not every discrepancy is profitable
- Markets can stay irrational
- Your edge is informational, not guaranteed

**Average Edge:** 3-8 cents
- After fees: 1-5 cents
- Depends on market liquidity
- Event timing matters

**ROI Target:** 15-30% annually
- Conservative position sizing
- Proper risk management
- Avoiding low-confidence trades

### Comparison to Traditional Arbitrage

| Metric | Traditional Arb | One-Sided Arb |
|--------|----------------|---------------|
| Risk | None (guaranteed) | Medium (market risk) |
| Edge | 1-2% | 5-15% potential |
| Win Rate | 100% | 55-65% |
| Capital Required | High (both sides) | Lower (one side) |
| Opportunity Size | Small | Larger |

## 🛠️ Implementation Steps

### Phase 1: Data Collection ✅ (Mostly Done)
- [x] Kalshi client with historical methods
- [x] DeltaBase integration guide
- [x] Polymarket client working
- [ ] Automated Kalshi data updates

### Phase 2: Market Matching 🔄 (In Progress)
- [x] Database schema
- [x] Basic matching logic
- [ ] Improved matching algorithm
- [ ] Correlation tracking

### Phase 3: Signal Generation ⏳ (To Do)
- [ ] Spread calculation
- [ ] Signal quality scoring
- [ ] Confidence metrics
- [ ] Historical backtesting

### Phase 4: Execution ⏳ (To Do)
- [ ] Polymarket order placement
- [ ] Position tracking
- [ ] Exit strategy
- [ ] Risk management

### Phase 5: Monitoring & Optimization ⏳ (Future)
- [ ] Performance analytics
- [ ] Strategy refinement
- [ ] Parameter tuning
- [ ] Automated trading

## 💡 Key Success Factors

1. **Data Quality**
   - Accurate Kalshi data (DeltaBase)
   - Real-time Polymarket data
   - Proper market matching

2. **Speed**
   - Fast signal generation
   - Quick order execution
   - Minimize latency

3. **Risk Management**
   - Position sizing
   - Stop losses
   - Diversification

4. **Discipline**
   - Follow the system
   - Don't chase trades
   - Accept losses

## 📚 Next Steps

To implement this strategy, we need to:

1. **Set up automated Kalshi data collection**
   - DeltaBase CSV downloader
   - Or DeltaBase API integration
   - Update schedule (daily or real-time)

2. **Build signal generation system**
   - Spread calculator
   - Confidence scoring
   - Alert system

3. **Implement Polymarket trading**
   - Order placement
   - Position management
   - Exit strategies

4. **Create monitoring dashboard**
   - Current positions
   - Active signals
   - Performance metrics

**Which component should we build first?**

---

**Status:** 📋 Strategy Defined
**Next:** 🔨 Implementation
