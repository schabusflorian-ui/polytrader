# 🌐 Polymarket Intelligence - Frontend Access Guide

## 🎯 Quick Access

**Open in your browser:**
```
http://localhost:5173
```

## 📍 Navigation

1. **Click "Market Intelligence"** in the left sidebar
2. **Click "🔴 Live Intelligence" tab** (should be the default/first tab)

## 📊 What You'll See Right Now

### Current Status (Markets View)
Since the Intelligence Service just started, you'll see:

✅ **Available Now:**
- Total markets: **572 markets** (and growing!)
- Market list with names and basic info
- Liquidity and volume data
- Service status indicator

⏳ **Coming Soon (analyzing...):**
- Quality scores (currently showing `null`)
- Trading opportunities (0 for now)
- Anomaly detection (0 for now)
- Intelligence insights

### How Long Until Intelligence Shows Up?

The Intelligence Service runs in phases:

1. **Discovery Phase** (CURRENT): ~2-5 minutes
   - Finding and syncing all Polymarket markets
   - You can see this working (markets count increasing: 272 → 572)

2. **Collection Phase** (NEXT): ~3-10 minutes
   - Gathering OHLCV data, orderbook snapshots
   - Building market history

3. **Analysis Phase** (THEN): ~2-5 minutes
   - Calculating quality scores
   - Detecting opportunities
   - Finding anomalies

**Total Time**: ~10-20 minutes for full intelligence

### Real-Time Updates

The frontend **auto-refreshes every 5 minutes**, so you'll see data appear automatically as the service generates it.

You can also click the **"Refresh" button** manually to check for new data.

## 🎨 What Each Section Shows

### 1. Service Statistics (Top Cards)
```
┌─────────────────┬─────────────────┬─────────────────┬─────────────────┐
│ Tracked Markets │ High Quality    │ Active Opps     │ Recent Anomalies│
│                 │ Markets         │                 │                 │
│      572        │       0         │        0        │        0        │
└─────────────────┴─────────────────┴─────────────────┴─────────────────┘
```

### 2. Top Quality Markets Table
Shows the best markets to trade based on:
- **Quality Score**: 0-100% (liquidity, spread, volume)
- **Liquidity**: Available capital
- **Volume (24h)**: Trading activity

### 3. Trading Opportunities
Real-time opportunities detected by the intelligence engine:
- **Type**: Mean reversion, arbitrage, momentum, etc.
- **Confidence**: How sure the system is (0-100%)
- **Description**: What the opportunity is

### 4. Recent Anomalies
Unusual market events:
- Volume spikes
- Liquidity drains
- Rapid price movements
- Unusual orderbook patterns

## 🔄 Current Backend Status

```bash
✅ Backend API:    http://localhost:8000 (RUNNING)
✅ Frontend:       http://localhost:5173 (RUNNING)
🔴 Intelligence:   RUNNING (Discovery Phase)
```

### Check Service Status Anytime

```bash
# View current stats
curl http://localhost:8000/api/intelligence/continuous/stats | python3 -m json.tool

# View tracked markets
curl "http://localhost:8000/api/intelligence/continuous/markets?limit=5" | python3 -m json.tool
```

## 🐛 Troubleshooting

### "No data showing in frontend"
- **Normal!** The service just started and is discovering markets
- Wait 10-20 minutes for full intelligence
- Click "Refresh" button to check for updates

### "Connection error"
- Check backend is running: `curl http://localhost:8000/health`
- Check frontend is running: Open http://localhost:5173

### "Service stopped"
- The Intelligence Service runs in the background
- Check logs: `tail -f /tmp/intelligence_service.log`
- Restart: `PYTHONPATH=src:$PYTHONPATH python3 scripts/start_intelligence_service.py`

## 📈 What to Expect

### After 10 minutes:
- Quality scores appear
- Some opportunities detected
- Market rankings populated

### After 30 minutes:
- Full intelligence coverage
- Anomaly detection active
- All 572+ markets analyzed

### After 1 hour:
- Historical patterns detected
- Trend analysis complete
- Full confidence in scores

## 🎯 Best Markets to Watch

Once intelligence is running, look for:
- **High quality scores** (>70%) - Most tradeable
- **High confidence opportunities** (>80%) - Best signals
- **Recent anomalies** - Potential edge

---

**🌐 Ready to explore!** Open http://localhost:5173 now and watch the intelligence appear in real-time!
