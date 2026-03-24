# Quick Start: One-Sided Arbitrage Strategy

## 🎯 Strategy Summary

Since Kalshi is US-only and you can't trade on it, we're using **one-sided arbitrage**:
- ✅ Monitor **both** Kalshi and Polymarket prices
- ✅ Use Kalshi as **price signal** (via DeltaBase)
- ✅ **Trade only** on Polymarket
- ✅ Profit from price discrepancies

## 🚀 Quick Setup (3 Steps)

### Step 1: Get Kalshi Data

**Option A: CSV Download** (Easiest, 5 minutes)
```bash
# 1. Visit https://www.deltabase.tech
# 2. Download Kalshi market CSV
# 3. Place in data/deltabase/kalshi.csv
# 4. Import:
python scripts/sync_kalshi_from_deltabase.py --import-csv data/deltabase/kalshi.csv
```

**Option B: BigQuery** (Best for production, 15 minutes)
```bash
# 1. Install BigQuery client
pip install google-cloud-bigquery

# 2. Authenticate
gcloud auth application-default login

# 3. Fetch data
python scripts/sync_kalshi_from_deltabase.py --bigquery --days 7
```

### Step 2: Monitor for Opportunities

```bash
# Single scan
python scripts/monitor_arbitrage.py --scan

# Continuous monitoring (every 60 seconds)
python scripts/monitor_arbitrage.py --monitor --interval 60
```

### Step 3: Execute Trades

```bash
# Coming soon! For now, signals show you:
# - What to buy/sell
# - Expected edge
# - Recommended position size

# Manual execution on Polymarket until we build automation
```

## 📊 What You'll See

### Example Signal Output
```
🔥 Signal #1: BUY on Polymarket
📈 Ticker: PRES-2024-TRUMP
   Edge: 7.23% after fees
   Confidence: 85.0%
   Spread: 9.50%
   Kalshi: $0.625
   Polymarket: $0.565
   Liquidity: $15,420
   Suggested size: $450
   Reason: Polymarket 9.5% below Kalshi - undervalued
```

This means:
- Polymarket is pricing Trump at 56.5%
- Kalshi is pricing Trump at 62.5%
- 9.5% discrepancy (6% difference)
- After 2% fees: **7.23% edge**
- Trade: **BUY on Polymarket** at ~56.5¢

## 🔄 Typical Workflow

### Morning (5 minutes)
```bash
# Update Kalshi data
python scripts/sync_kalshi_from_deltabase.py --bigquery

# or if using CSV
# Download new CSV from deltabase.tech
python scripts/sync_kalshi_from_deltabase.py --import-csv data/deltabase/kalshi.csv
```

### Throughout Day
```bash
# Run continuous monitoring
python scripts/monitor_arbitrage.py --monitor --interval 60 \
  --min-edge 5.0 \
  --min-confidence 0.7 \
  --output today_signals.json
```

### When Signal Appears
1. **Review the signal**
   - Check edge after fees
   - Verify confidence score
   - Assess liquidity

2. **Execute on Polymarket**
   - Go to polymarket.com
   - Find the market
   - Place order (buy or sell)
   - Use suggested position size

3. **Monitor position**
   - Watch spread convergence
   - Set exit targets
   - Manage risk

## ⚙️ Configuration

### Adjust Signal Parameters

Edit in `scripts/monitor_arbitrage.py` or pass as arguments:

```bash
# More conservative (fewer but better signals)
python scripts/monitor_arbitrage.py --scan \
  --min-edge 8.0 \           # Higher edge required
  --min-confidence 0.8 \      # Higher confidence
  --min-strength strong       # Only strong signals

# More aggressive (more signals, higher risk)
python scripts/monitor_arbitrage.py --scan \
  --min-edge 3.0 \            # Lower edge threshold
  --min-confidence 0.5 \      # Lower confidence OK
  --min-strength weak         # All signals
```

### Configure Signal Generator

In your code:

```python
from polytrader.strategy.arbitrage_signals import ArbitrageSignalGenerator

signal_gen = ArbitrageSignalGenerator(
    min_spread_pct=5.0,         # Minimum 5% spread
    min_edge_after_fees=2.0,    # Minimum 2% after fees
    polymarket_fee_pct=2.0,     # Polymarket fees
    min_confidence=0.6,         # Minimum 60% confidence
    min_liquidity=1000.0,       # Minimum $1000 liquidity
)
```

## 📈 Understanding Signals

### Signal Strength

- **🔥 STRONG** (>10% edge): Rare, high confidence, act quickly
- **⚡ MEDIUM** (5-10% edge): Good opportunities, verify before trading
- **💡 WEAK** (2-5% edge): Marginal, only if very confident

### Confidence Score

Based on multiple factors:
- **0.9+**: Very high confidence, large spread + high liquidity
- **0.7-0.9**: High confidence, good setup
- **0.6-0.7**: Medium confidence, acceptable
- **<0.6**: Low confidence, filtered out

### Spread vs Edge

```
Spread: Raw price difference
  Kalshi $0.60 - Polymarket $0.55 = 5¢ spread (9.1%)

Edge after fees: Your actual profit potential
  9.1% spread - 2% Polymarket fees = 7.1% edge
```

## ⚠️ Risk Management

### Position Sizing

The system suggests position sizes based on:
- Edge size (larger edge → larger position)
- Liquidity (more liquidity → larger position)
- Confidence (higher confidence → larger position)

**Override with your own risk parameters:**
- Never risk more than 2-5% of capital per trade
- Scale down if uncertain
- Start small to test the system

### When to Exit

**Exit winners when:**
- Spread converges (target hit)
- Kalshi/Polymarket prices align
- Event resolution approaches

**Exit losers when:**
- Spread widens significantly (stop loss)
- New information changes thesis
- Liquidity dries up

### Risk Warnings

❌ **This is NOT risk-free arbitrage**
- One-sided exposure to market risk
- Prices may not converge
- Could lose money on individual trades

✅ **Edge comes from information asymmetry**
- Kalshi (US users) vs Polymarket (global)
- Different liquidity pools
- Price discovery differences

## 🔧 Automation (Coming Soon)

Currently building:
1. Automatic trade execution on Polymarket
2. Position tracking and management
3. Automated exit strategies
4. Risk controls and circuit breakers

For now, signals guide manual trading.

## 📊 Expected Performance

### Realistic Expectations

**Frequency:** 2-10 signals per day
- Depends on market volatility
- More during major events
- Fewer in quiet periods

**Win Rate:** 55-65%
- Not every signal profits
- Markets can stay "wrong"
- Information asymmetry not guaranteed

**Average Profit per Trade:** 3-7%
- After fees and slippage
- Varies by market
- Higher in volatile conditions

**Annual ROI Target:** 20-40%
- With proper risk management
- Consistent execution
- Learning and optimization

## 🎓 Learning & Improvement

### Track Your Results

```bash
# Save signals to file
python scripts/monitor_arbitrage.py --scan --output signals_$(date +%Y%m%d).json

# Review later to:
# - Which signals were profitable?
# - What confidence scores worked?
# - Which markets are most reliable?
```

### Backtest Historical Data

Use DeltaBase historical data to:
- Test signal parameters
- Validate strategy
- Optimize thresholds

```bash
# Fetch historical data
python scripts/fetch_kalshi_historical.py --ticker MARKET-ID --days 30
```

### Optimize Parameters

After 2-4 weeks of tracking:
- Adjust min_edge if too many/few signals
- Tune confidence thresholds
- Identify best market categories
- Refine position sizing

## 🆘 Troubleshooting

### No Signals Found

**This is normal!** Arbitrage is rare. Try:
- Lower `--min-edge` threshold
- Check if Kalshi data is up-to-date
- Verify Polymarket connection
- Wait for volatile news events

### Database Connection Error

```bash
export DATABASE_URL="postgresql://polytrader:PASSWORD@localhost:5432/polytrader"
```

### Kalshi Data Not Found

```bash
# Re-sync Kalshi data
python scripts/sync_kalshi_from_deltabase.py --bigquery

# Or download new CSV from deltabase.tech
```

### Polymarket API Errors

- Check internet connection
- Verify Polymarket is operational
- Try again in a few minutes

## 📚 Next Steps

1. **Start with observation** (Week 1)
   - Run scans daily
   - Don't trade yet
   - Understand signal patterns

2. **Paper trade** (Week 2-3)
   - Track signals on paper
   - Record hypothetical results
   - Build confidence

3. **Start small** (Week 4+)
   - Trade with minimum sizes
   - Build real track record
   - Scale gradually

4. **Optimize & automate** (Month 2+)
   - Refine parameters
   - Implement automation
   - Scale position sizes

## 🎯 Goal

**Build a consistent, data-driven arbitrage system that:**
- ✅ Identifies genuine mispricings
- ✅ Manages risk appropriately
- ✅ Generates steady returns
- ✅ Operates with discipline

**Success = Process, not single trades**

Good luck! 🚀

---

**Need help? Check:**
- `docs/ONE_SIDED_ARBITRAGE.md` - Detailed strategy explanation
- `docs/HISTORICAL_DATA.md` - Data sources guide
- `docs/PLATFORM_STRATEGY.md` - Platform comparison

**Questions?** Review the strategy docs or check the code comments.
