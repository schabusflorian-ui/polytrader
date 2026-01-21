# Agent 5 (Timing Master) - Paper Trading Deployment Guide

**Status:** ✅ Ready for deployment  
**Date:** January 20, 2026

---

## 🚀 Quick Start

### Basic Deployment (Default Settings)

```bash
# Run with defaults: $10,000 capital, 24 hours, 15-minute checks
python3 scripts/agent_05_paper_trading.py
```

### Custom Deployment

```bash
# Custom capital, position size, and duration
python3 scripts/agent_05_paper_trading.py \
    --capital 50000 \
    --max-position 1000 \
    --max-markets 30 \
    --duration 168 \
    --interval 10
```

### Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `--capital` | 10000 | Initial capital (simulated USD) |
| `--max-position` | 500 | Maximum position size per trade |
| `--max-markets` | 20 | Maximum concurrent markets to monitor |
| `--duration` | 24 | Trading duration in hours |
| `--interval` | 15 | Market check interval in minutes |

---

## 📊 What It Does

### Active Strategies

Agent 5 runs **three timing-based strategies simultaneously**:

1. **TimeDecayStrategy**
   - Enters 1-7 days before market resolution
   - Exits 1 hour before settlement
   - Focuses on event-driven timing
   - Risk: -8% SL, +20% TP, trailing stop

2. **TemporalPatternStrategy**
   - Detects time-of-day patterns
   - Identifies day-of-week behaviors
   - Analyzes intraday volatility
   - Risk: -8% SL, +20% TP, 2-3 day exit

3. **OptimalTimingStrategy**
   - Calculates optimal entry windows
   - Uses convergence models
   - Dynamic hold period optimization
   - Risk: -7% SL, +18% TP, variable exit

### Market Selection

**Preferred Markets:**
- **Categories:** Sports, Crypto, Entertainment, Politics
- **Time to Resolution:** 1 hour to 30 days
- **Min Liquidity:** $1,000
- **Status:** Open markets only

### Trading Logic

**Every Check Interval:**
1. Scan eligible markets (up to `max_markets`)
2. Generate signals from all 3 strategies
3. Execute high-confidence signals
4. Monitor active positions
5. Close positions on exit conditions
6. Report performance

---

## 📈 Monitoring

### Real-Time Output

The script provides live updates showing:

```
======================================================================
AGENT 5 PAPER TRADING STATUS - 2026-01-20 18:30:00
======================================================================

Runtime: 2:15:00
Capital: $10,450.00 (Start: $10,000.00)

Positions:
  Active: 5
  Closed: 8

Signals Generated:
  time_decay: 12
  temporal_pattern: 6
  optimal_timing: 9
  Total: 27

Active Positions:
  • abc123 | time_decay | $500.00 | 1:30:00
  • def456 | optimal_timing | $450.00 | 0:45:00
  ...
======================================================================
```

### Log Output

Logs are written to the standard logger:
- Signal generation events
- Position opens/closes
- Market scanning
- Errors and warnings

---

## 🛡️ Risk Management

### Built-In Controls

**Position Sizing:**
- Maximum position size (default: $500)
- Kelly fraction weighting by confidence
- 2% risk per trade limit

**Portfolio Risk:**
- Max category exposure: $2,000
- Max drawdown: 15%
- Position diversification across strategies

**Time-Based Exits:**
- Auto-close after 5 days if not closed
- Exit 1 hour before market resolution (TimeDecay)
- Pattern-based exits (TemporalPattern)
- Convergence-based exits (OptimalTiming)

---

## 📁 Output & Results

### During Execution

**Status Updates:**
- Printed every check interval
- Shows current capital, positions, and signals
- Lists active positions with hold times

**Logs:**
- All events logged to standard output
- Structured logging for analysis
- Error tracking and warnings

### After Completion

**Final Report:**
```
======================================================================
AGENT 5 PAPER TRADING - FINAL REPORT
======================================================================

Total Runtime: 24:00:00

Performance:
  Starting Capital: $10,000.00
  Ending Capital: $10,850.00
  Total P&L: $850.00 (+8.50%)

Trading Activity:
  Total Signals: 47
  Positions Opened: 23
  Positions Closed: 21
  Still Active: 2

Signals by Strategy:
  time_decay: 18 (38.3%)
  temporal_pattern: 12 (25.5%)
  optimal_timing: 17 (36.2%)

======================================================================
```

---

## 🔧 Technical Details

### Database Requirements

- **PostgreSQL** with market data
- **Tables needed:**
  - `markets` - Active markets
  - `outcomes` - Market outcomes
  - `ohlcv_bars` - Price history (5-minute bars)
  - `orderbook_snapshots` - Orderbook data

### Data Requirements

**For each market:**
- Recent OHLCV data (at least 10 bars)
- Market metadata (end_date, liquidity, category)
- Outcome information
- Orderbook snapshots (optional)

### Performance Considerations

**Resource Usage:**
- **Memory:** ~200-500 MB depending on markets
- **CPU:** Low (mostly I/O bound)
- **Database:** Moderate queries every interval

**Optimization:**
- Increase `--interval` for less frequent checks
- Decrease `--max-markets` for faster analysis
- Use indexes on market/outcome/ohlcv tables

---

## 🐛 Troubleshooting

### Common Issues

**No signals generated:**
- Check if markets meet timing criteria (1 hour to 30 days)
- Verify OHLCV data exists for markets
- Lower `min_signal_strength` in strategies
- Check database has recent data

**Database connection errors:**
- Verify PostgreSQL is running
- Check connection string in config
- Ensure database has required tables

**Import errors:**
- Run from project root
- Ensure all dependencies installed
- Check Python path includes `src/`

**Strategy errors:**
- Check logs for specific strategy failures
- Verify market data completeness
- May need to handle edge cases in data

---

## 🔄 Deployment Options

### Development Mode (Short Run)

```bash
# Quick 1-hour test
python3 scripts/agent_05_paper_trading.py --duration 1 --interval 5
```

### Production Mode (24/7)

```bash
# Run continuously with restart on failure
while true; do
    python3 scripts/agent_05_paper_trading.py --duration 168 --interval 15
    echo "Restarting in 60 seconds..."
    sleep 60
done
```

### Background Mode

```bash
# Run in background with logs
nohup python3 scripts/agent_05_paper_trading.py \
    --duration 168 \
    --interval 15 \
    > agent05_paper_trading.log 2>&1 &

# Check status
tail -f agent05_paper_trading.log

# Stop
pkill -f agent_05_paper_trading
```

### Supervised Mode (Recommended)

```bash
# Using systemd (Linux) or similar
# Create service file: /etc/systemd/system/agent05-paper-trading.service

[Unit]
Description=Agent 5 Paper Trading
After=network.target postgresql.service

[Service]
Type=simple
User=polytrader
WorkingDirectory=/path/to/polytrader
ExecStart=/usr/bin/python3 scripts/agent_05_paper_trading.py --duration 999999
Restart=always
RestartSec=60

[Install]
WantedBy=multi-user.target

# Enable and start
sudo systemctl enable agent05-paper-trading
sudo systemctl start agent05-paper-trading
sudo systemctl status agent05-paper-trading
```

---

## 📊 Performance Expectations

### Signal Generation

**Expected Ranges (per 24 hours):**
- **TimeDecayStrategy:** 10-30 signals
  - Higher near market resolutions
  - Focuses on sports, entertainment
  
- **TemporalPatternStrategy:** 5-20 signals
  - More during high-volatility hours
  - Weekend vs weekday patterns
  
- **OptimalTimingStrategy:** 10-25 signals
  - Based on convergence quality
  - Balanced across categories

**Total:** 25-75 signals per day (typical)

### Position Management

**Typical Metrics:**
- Average hold time: 6-48 hours
- Average position size: $300-500
- Concurrent positions: 5-15
- Win rate: TBD (requires backtesting)

---

## 🎯 Success Criteria

### Healthy Operation

✅ **Signal Generation:**
- At least 10 signals per day
- All 3 strategies generating signals
- No repeated errors in logs

✅ **Position Management:**
- Positions opening and closing
- Risk controls enforced
- No stuck positions

✅ **Performance:**
- Capital not depleted
- Reasonable position distribution
- System running continuously

### Warning Signs

⚠️ **Investigate if:**
- Zero signals for >6 hours
- All positions from single strategy
- Frequent database errors
- Memory/CPU spikes
- Capital declining >10%

---

## 📞 Support & Monitoring

### Key Metrics to Track

1. **Signal rate** - Signals per hour/day
2. **Position count** - Active vs closed
3. **Capital trajectory** - Current vs starting
4. **Strategy distribution** - Balance across 3 strategies
5. **Error rate** - Failed analyses/executions

### Logging

**Log Levels:**
- `INFO`: Normal operations (signals, positions)
- `WARNING`: Recoverable issues (missing data, failed analysis)
- `ERROR`: Critical issues (database errors, crashes)

**Important Logs:**
- `signal_generated` - Signal created
- `position_opened` - Position entered
- `position_closed` - Position exited
- `market_scan` - Markets analyzed
- `strategy_analysis_failed` - Strategy error

---

## 🎓 Next Steps

### After Paper Trading

1. **Analyze Results:**
   - Review signal quality
   - Check strategy performance
   - Identify patterns

2. **Optimize Parameters:**
   - Adjust confidence thresholds
   - Tune position sizing
   - Refine market filters

3. **Validate Strategy:**
   - Compare to backtest results
   - Check for overfitting
   - Verify risk controls

4. **Consider Live Trading:**
   - If paper trading successful
   - With appropriate capital
   - Start small and scale

---

## ✅ Pre-Deployment Checklist

Before starting paper trading, verify:

- [ ] Database is accessible and populated
- [ ] Python dependencies installed
- [ ] Script has execute permissions
- [ ] Sufficient disk space for logs
- [ ] Monitoring in place
- [ ] Understand all parameters
- [ ] Know how to stop the process
- [ ] Have reviewed this guide

---

## 🚀 Ready to Deploy!

Agent 5 is production-ready and waiting to demonstrate its timing mastery!

**Start with a test run:**
```bash
python3 scripts/agent_05_paper_trading.py --duration 1 --interval 5
```

**Then deploy for real:**
```bash
python3 scripts/agent_05_paper_trading.py --duration 168 --interval 15
```

**Good luck with the Timing Master! ⏰📈**

---

*Last Updated: January 20, 2026*  
*Agent 5 Paper Trading Guide v1.0*
