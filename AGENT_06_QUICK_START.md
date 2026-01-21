# Agent 6 - Quick Start Guide

**🚀 Ready to start paper trading and data collection!**

---

## ⚡ Quick Commands

### 1. Start Enhanced Data Collection
```bash
cd /Users/florianschabus/polytrader
python3 scripts/start_agent06_enhanced_collection.py
```
**Leave running in Terminal 1**

---

### 2. Start Paper Trading (24 hours)
```bash
cd /Users/florianschabus/polytrader
python3 scripts/agent06_paper_trading.py \
  --capital 10000 \
  --duration 24 \
  --interval 60 \
  --max-positions 10
```
**Leave running in Terminal 2**

---

### 3. Check Progress

**Paper Trading Results:**
```bash
cat agent06_paper_trading_results.json | jq .
```

**Data Collection Status:**
```bash
python3 scripts/check_data_collection.py
```

---

## 📊 What to Expect

### Data Collection (Terminal 1)
```
✅ Connected to RTDS
✅ Connected to WebSocket (fallback)
📊 Subscribed to 15 markets
📈 Collecting orderbook updates...
   - Market ABC123: Spread 2.5%, Depth $5,234
   - Market DEF456: Spread 1.8%, Depth $12,456
```

### Paper Trading (Terminal 2)
```
📊 AGENT 6 PAPER TRADING STATISTICS
⏱️  Time Elapsed: 1:15:30
💰 Initial Capital: $10,000.00
💵 Current Capital: $10,234.56
📈 Open Positions: 3

📊 Trades Executed: 12
🎯 Signals Generated: 28

💵 P&L Breakdown:
   Trading P&L: $234.56
   Maker Rebates: $12.34
   Total Return: $246.90 (2.47%)
```

---

## 🎯 Success Criteria (24-hour test)

| Metric | Good | Excellent |
|--------|------|-----------|
| Return | > 1% | > 3% |
| Trades | 10-30 | 30-50 |
| Win Rate | > 50% | > 55% |
| Max Drawdown | < 5% | < 3% |
| Signals/Hour | 1-3 | 3-5 |

---

## 🔧 Troubleshooting

### No Signals Generated
- Check if data collection is running (Terminal 1)
- Verify markets have orderbook data
- Wait 5-10 minutes for data to populate

### Collection Errors
- Check network connection
- Verify Polymarket API is accessible
- Try restarting collection script

### Low Win Rate (< 45%)
- Markets may be too efficient (bot-dominated)
- Increase `min_spread_bps` in strategies
- Focus on lower-volume markets

---

## 📝 After 24 Hours

### Review Results
```bash
python3 -c "
import json
with open('agent06_paper_trading_results.json', 'r') as f:
    data = json.load(f)
    print(f'Total Return: {data[\"total_return_pct\"]:.2f}%')
    print(f'Trades: {data[\"total_trades\"]}')
    print(f'Win Rate: {data[\"win_rate\"]:.1f}%')
    print(f'Sharpe Ratio: {data.get(\"sharpe_ratio\", 0):.2f}')
"
```

### If Profitable (> 1% return, > 50% win rate)
✅ Continue for 7 days  
✅ Start planning live deployment  
✅ Calculate optimal position sizes  

### If Break-Even (0-1% return)
🔧 Tune strategy parameters  
🔧 Increase spread thresholds  
🔧 Focus on better markets  

### If Unprofitable (< 0% return)
❌ Stop and analyze  
❌ Review losing trades  
❌ Adjust strategy logic  

---

## 💡 Pro Tips

1. **Run both terminals in parallel** - Data collection feeds paper trading
2. **Monitor first hour closely** - Catch errors early
3. **Check results every 4-6 hours** - Adjust if needed
4. **Save logs** - Useful for debugging
5. **Start small** - 24 hours before committing to 7 days

---

## 🚀 Next Steps After Success

1. ✅ Run 7-day paper trading
2. ✅ Register Agent 6 officially
3. ✅ Run backtests
4. ✅ Deploy with $100-500 real capital
5. ✅ Scale up gradually

---

*Ready? Run the commands above and let Agent 6 start trading!* 🎯
