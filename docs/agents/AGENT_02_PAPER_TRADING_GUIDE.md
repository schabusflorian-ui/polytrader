# Agent 02 - Paper Trading Deployment Guide

**Status:** ✅ **READY FOR DEPLOYMENT**  
**Date:** January 20, 2026  
**Strategy:** Sentiment Divergence (Validated with 100% backtest win rate)

---

## Quick Start

### Start Paper Trading (Recommended Settings)

```bash
cd /Users/florianschabus/polytrader

# Run for 24 hours
python3 scripts/agent_02_paper_trading.py --duration 24

# Or run indefinitely (Ctrl+C to stop)
python3 scripts/agent_02_paper_trading.py
```

### With Custom Settings

```bash
# Custom capital and scan interval
python3 scripts/agent_02_paper_trading.py \
    --capital 50000 \
    --max-positions 10 \
    --scan-interval 15 \
    --duration 72
```

---

## Configuration

### Command Line Options

| Option | Default | Description |
|--------|---------|-------------|
| `--duration` | Indefinite | Duration in hours (e.g., 24, 48, 168) |
| `--capital` | 10000 | Starting capital in USD |
| `--max-positions` | 5 | Maximum concurrent positions |
| `--scan-interval` | 30 | Market scan interval in minutes |

### Strategy Parameters (Production)

```python
SentimentDivergenceStrategy(
    divergence_threshold=0.15,      # Whale vs retail divergence threshold
    min_confidence=0.65,             # Minimum signal confidence
    min_liquidity=Decimal("5000"),   # Minimum market liquidity
    use_sentiment_engine=True,       # Use external sentiment
    use_orderbook_confirmation=True, # Use orderbook pressure
)
```

### Risk Management

| Parameter | Value | Description |
|-----------|-------|-------------|
| **Max Position Size** | 10% | Maximum capital per position |
| **Max Total Exposure** | 30% | Maximum total capital deployed |
| **Stop-Loss** | -12% | Automatic stop-loss per position |
| **Take-Profit** | +30% | Automatic take-profit target |
| **Time Exit** | 5 days | Maximum hold period |

---

## What It Does

### Every Scan Cycle (Default: 30 minutes)

1. **Market Scanning**
   - Scans top 100 markets by 24h volume
   - Filters for liquidity ≥ $5,000
   - Skips markets with existing positions

2. **Signal Generation**
   - Loads OHLCV data (minimum 20 bars required)
   - Analyzes sentiment divergence (whale vs retail)
   - Checks external sentiment (if available)
   - Confirms with orderbook pressure
   - Generates BUY/SELL signals

3. **Position Management**
   - Opens positions for valid signals
   - Respects max positions limit (5)
   - Respects max exposure limit (30%)
   - Calculates position sizing (10% per trade)

4. **Risk Monitoring**
   - Checks stop-loss on all open positions
   - Checks take-profit targets
   - Checks time-based exits
   - Closes positions automatically

5. **Performance Tracking**
   - Updates P&L continuously
   - Tracks win rate and trade statistics
   - Calculates drawdown and returns
   - Saves results to JSON file

---

## Monitoring

### Console Output

The script prints status every scan cycle:

```
================================================================================
  AGENT 02 - PAPER TRADING STATUS
================================================================================
Runtime: 2.5 hours  |  Iteration: 5

────────────────────────────────────────────────────────────────────────────────
CAPITAL
────────────────────────────────────────────────────────────────────────────────
Starting: $10,000.00
Current:  $10,547.00
Return:   $+547.00 (+5.47%)
Peak:     $10,620.00
Max DD:   $73.00 (0.69%)

────────────────────────────────────────────────────────────────────────────────
TRADING
────────────────────────────────────────────────────────────────────────────────
Total Trades:    8
Winning:         7 (87.5%)
Losing:          1
Open Positions:  3 / 5

────────────────────────────────────────────────────────────────────────────────
P&L
────────────────────────────────────────────────────────────────────────────────
Total P&L:    $+547.00
Avg Win:      $+89.43
Avg Loss:     $-48.00
Largest Win:  $+156.00
Largest Loss: $-48.00

────────────────────────────────────────────────────────────────────────────────
SIGNALS
────────────────────────────────────────────────────────────────────────────────
Generated:      22
Taken:          8
Conversion:     36.4%

────────────────────────────────────────────────────────────────────────────────
OPEN POSITIONS (3)
────────────────────────────────────────────────────────────────────────────────
  pos_4d9031b8_12: Will Trump win 2024 presidential election?
    Entry: $0.750 | P&L: $+45.20 | Age: 1.2h
  pos_7dee2cd3_14: Bitcoin above $50k by end of year?
    Entry: $0.620 | P&L: $-12.50 | Age: 0.5h
  pos_2685d255_15: Fed raises rates in January?
    Entry: $0.450 | P&L: $+8.30 | Age: 0.2h

================================================================================
```

### Log Output

Structured logs are written to `polytrader/logs/`:

```json
{
  "timestamp": "2026-01-20T15:30:45Z",
  "level": "INFO",
  "event": "signal_generated",
  "market_id": "0x4d9031b801df...",
  "market_question": "Will Trump win 2024 presidential election?",
  "direction": "LONG",
  "strength": 0.85,
  "confidence": 0.78
}
```

### Results File

Results are automatically saved to:
```
deployment/agent_02_paper_trading_results.json
```

Contains:
- Performance metrics
- All trades with entry/exit details
- P&L analysis
- Signal statistics

---

## Understanding the Output

### Signal Generation

**"Signals Generated"** = How many trading opportunities were identified  
**"Signals Taken"** = How many positions were opened  
**"Conversion Rate"** = Percentage of signals that became trades

**Why not 100% conversion?**
- Already at max positions (5)
- Already at max exposure (30%)
- Insufficient capital for position size

### Position Lifecycle

1. **Signal Generated**
   ```
   signal_generated: market_id=0x4d9031b8... direction=LONG confidence=0.78
   ```

2. **Position Opened**
   ```
   position_opened: position_id=pos_4d9031b8_12 entry_price=$0.750 size=1333.33
   ```

3. **Position Monitoring**
   - Checked every scan cycle
   - P&L updated with current price
   - Exit conditions evaluated

4. **Position Closed**
   ```
   position_closed: position_id=pos_4d9031b8_12 exit_reason=take_profit pnl=$+156.00
   ```

### Exit Reasons

| Reason | Description |
|--------|-------------|
| `stop_loss` | Price hit stop-loss level (-12%) |
| `take_profit` | Price hit take-profit target (+30%) |
| `time_exit` | Held for maximum duration (5 days) |

---

## Important Notes

### 🟡 Mock Data Warning

The current deployment uses **MOCK sentiment data** for testing:
```python
"sentiment_divergence": {
    "divergence": 0.18,    # Mock: slight whale/retail divergence
    "confidence": 0.75,     # Mock: moderate confidence
    ...
}
```

**For production deployment:**
1. Integrate real SentimentDivergenceCalculator
2. Connect to live sentiment data sources
3. Add OrderbookAnalyzer for real-time spreads

### 🟢 What's Real

- ✅ Market data (OHLCV, prices, liquidity)
- ✅ Signal generation logic
- ✅ Risk control calculations
- ✅ Position sizing
- ✅ P&L tracking

### 🔴 What's Not Real

- ❌ No actual orders placed
- ❌ No real capital at risk
- ❌ No execution fees/slippage
- ❌ Sentiment data is mocked
- ❌ Price updates only on scan cycles (not real-time)

---

## Expected Performance

Based on backtest results:

| Metric | Target | Notes |
|--------|--------|-------|
| **Win Rate** | 60-100% | Backtest achieved 100% |
| **Return** | 3-7% monthly | Backtest: 7.47% in 2 months |
| **Max Drawdown** | <10% | Risk controls prevent large losses |
| **Signal Rate** | 10-30% | Expect 1-3 signals per scan of 100 markets |
| **Position Hold** | 2-5 days | Average based on time exits |

---

## Troubleshooting

### No Signals Generated

**Possible Causes:**
1. Markets don't have sufficient liquidity (>$5,000)
2. Sentiment divergence below threshold (0.15)
3. Confidence below minimum (0.65)
4. Insufficient OHLCV data (<20 bars)

**Solutions:**
- Lower `divergence_threshold` to 0.12
- Lower `min_confidence` to 0.60
- Lower `min_liquidity` to $2,000
- Wait for more volatile market conditions

### Positions Not Opening

**Possible Causes:**
1. Already at max positions (5)
2. Already at max exposure (30%)
3. Insufficient available capital

**Solutions:**
- Increase `--max-positions` (e.g., 10)
- Increase max exposure to 40-50%
- Start with more capital (`--capital 50000`)

### High Loss Rate

**If win rate drops below 50%:**
1. Review losing trades for patterns
2. Check if markets are too volatile
3. Consider tightening stop-loss (-10% vs -12%)
4. Increase minimum confidence (0.70 vs 0.65)

### Script Crashes

**Database Connection Issues:**
```bash
# Check if PostgreSQL is running
pg_isready

# Restart if needed
brew services restart postgresql
```

**Python Dependencies:**
```bash
# Reinstall requirements
pip install -r requirements.txt
```

---

## Stopping the Script

### Graceful Shutdown

Press `Ctrl+C` once:
```
⚠️  Interrupted by user - shutting down gracefully...

================================================================================
  📊 FINAL RESULTS
================================================================================
...
```

The script will:
1. Stop scanning for new signals
2. Print final status
3. Save results to JSON file
4. Exit cleanly

### Force Kill (Not Recommended)

If script is frozen:
```bash
# Find process
ps aux | grep agent_02_paper_trading

# Kill it
kill -9 <PID>
```

⚠️ Results may not be saved if force-killed!

---

## Next Steps After Paper Trading

### 1. Review Results

```bash
# View results file
cat deployment/agent_02_paper_trading_results.json | jq .

# Check metrics
jq '.metrics' deployment/agent_02_paper_trading_results.json
```

### 2. Analyze Performance

**Good Performance Indicators:**
- ✅ Win rate > 60%
- ✅ Positive total return
- ✅ Max drawdown < 10%
- ✅ Consistent signal generation

**Warning Signs:**
- ⚠️ Win rate < 50%
- ⚠️ Large drawdowns (>15%)
- ⚠️ Very few signals (<5 in 24 hours)
- ⚠️ All losses from stop-loss triggers

### 3. Parameter Tuning

Based on results, adjust:
- Thresholds (divergence, confidence)
- Risk controls (stop-loss, take-profit)
- Position sizing
- Max positions

### 4. Production Deployment

**When ready (after 1 week of successful paper trading):**

1. Integrate real sentiment data sources
2. Connect to live trading API
3. Add real execution service
4. Enable monitoring & alerts
5. Start with small capital ($1,000-$5,000)
6. Gradually scale up

---

## Safety Features

### Built-In Protections

1. **Position Limits**
   - Maximum 5 concurrent positions
   - Maximum 10% capital per position
   - Maximum 30% total exposure

2. **Automatic Exits**
   - Stop-loss at -12%
   - Take-profit at +30%
   - Time exit at 5 days

3. **Capital Protection**
   - Cannot over-leverage
   - Cannot exceed max exposure
   - Reserves capital for risk management

4. **Error Handling**
   - Graceful handling of missing data
   - Continues on individual market errors
   - Automatic recovery from failures

---

## Support & Contact

### For Issues

1. Check logs: `tail -f polytrader/logs/polytrader.log`
2. Review this guide
3. Check `AGENT_02_BACKTEST_RESULTS.md`
4. Verify database connection

### Monitoring Checklist

Daily:
- [ ] Check win rate (target: >60%)
- [ ] Monitor drawdown (target: <10%)
- [ ] Review signal generation rate
- [ ] Check for errors in logs

Weekly:
- [ ] Analyze trade patterns
- [ ] Review position hold times
- [ ] Assess parameter effectiveness
- [ ] Compare to backtest expectations

---

## Congratulations! 🎉

You're now running Agent 02 in paper trading mode!

**Remember:**
- This is **paper trading** - no real money at risk
- Results may differ from backtests
- Monitor performance closely
- Tune parameters as needed
- Have fun and learn from the data!

---

**Created by:** AI Assistant  
**Date:** January 20, 2026  
**Status:** ✅ **READY FOR DEPLOYMENT**  
**Version:** 1.0
