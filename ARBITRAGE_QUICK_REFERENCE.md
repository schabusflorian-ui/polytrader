# Cross-Platform Arbitrage - Quick Reference Card

Quick commands and key information for daily operations.

---

## 🚀 Quick Start (3 Commands)

```bash
# 1. Setup
./scripts/setup_arbitrage.sh

# 2. Test
python3 examples/arbitrage_cost_demo.py

# 3. Start
python3 -m polytrader.data.alternative.arbitrage_service
```

---

## 📊 Key Metrics

### Cost Structure (per $1,000 trade)
- **Kalshi Fees**: $70 (7%)
- **Slippage**: $25-50 (2.5-5%)
- **Other Costs**: $6 (0.6%)
- **Total**: $101-126 (10-13%)

### Profitability Targets
- **Breakeven**: 11% price differential
- **Minimum**: 12% differential = 1% net profit
- **Good**: 15% differential = 4% net profit  
- **Excellent**: 20% differential = 9% net profit

### Optimal Position Sizing
- **Small** ($500-$2.5k): Best % returns (4-4.5%)
- **Medium** ($5k-$10k): Good returns (3-4%)
- **Large** (>$25k): Often unprofitable

---

## 💻 Common Commands

### Testing
```bash
# Cost calculator demo (works without dependencies)
python3 examples/arbitrage_cost_demo.py

# Full system test (needs fuzzywuzzy)
python3 tests/verify_arbitrage.py

# Check dependencies
pip list | grep fuzzy
```

### Database
```bash
# Run migrations
psql $DATABASE_URL -f migrations/030_enhance_cross_platform_matches.sql
psql $DATABASE_URL -f migrations/031_enhance_cross_platform_prices.sql
psql $DATABASE_URL -f migrations/032_add_arbitrage_opportunities.sql

# Check tables
psql $DATABASE_URL -c "SELECT COUNT(*) FROM cross_platform_markets;"
psql $DATABASE_URL -c "SELECT COUNT(*) FROM arbitrage_opportunities WHERE detected_at > NOW() - INTERVAL '24 hours';"

# View recent opportunities
psql $DATABASE_URL -c "SELECT * FROM arbitrage_opportunities ORDER BY detected_at DESC LIMIT 10;"
```

### Service Management
```python
# Start service
from polytrader.data.alternative.arbitrage_service import CrossPlatformArbitrageService
service = CrossPlatformArbitrageService(min_net_profit=0.03, update_interval_seconds=60)
await service.start()

# Stop service
await service.stop()

# One-time detection
opportunities = await service.detect_opportunities_now()
```

---

## 🔍 API Endpoints

### Market Verification
```bash
# Get pending matches (need manual verification)
curl http://localhost:8000/api/cross-platform/matches/pending

# Verify a match
curl -X POST http://localhost:8000/api/cross-platform/matches/{id}/verify \
  -H "Content-Type: application/json" \
  -d '{"verified": true, "notes": "Confirmed match"}'

# Get verified matches
curl http://localhost:8000/api/cross-platform/matches/verified
```

### Opportunities
```bash
# Get current opportunities
curl http://localhost:8000/api/cross-platform/arbitrage/opportunities

# Filter by minimum differential
curl "http://localhost:8000/api/cross-platform/arbitrage/opportunities?min_differential=0.12"
```

---

## 📈 Monitoring Queries

### Hourly Performance
```sql
SELECT 
    COUNT(*) as opportunities,
    AVG(net_profit_pct) as avg_profit,
    MAX(net_profit_pct) as best_profit
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '1 hour'
  AND status = 'active';
```

### Top Markets
```sql
SELECT 
    polymarket_market_id,
    COUNT(*) as count,
    AVG(net_profit_pct) as avg_profit
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '24 hours'
GROUP BY polymarket_market_id
ORDER BY count DESC
LIMIT 10;
```

### Execution Stats
```sql
SELECT 
    status,
    COUNT(*) as count,
    AVG(net_profit_pct) as avg_net_profit,
    AVG(realized_profit) FILTER (WHERE status = 'executed') as avg_realized
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '7 days'
GROUP BY status;
```

---

## ⚙️ Configuration (.env)

```bash
# Minimum settings
DATABASE_URL=postgresql://user:pass@localhost/polytrader
ARBITRAGE_ENABLED=true
ARBITRAGE_MIN_NET_PROFIT=0.03

# Recommended settings
ARBITRAGE_UPDATE_INTERVAL=60
ARBITRAGE_MAX_POSITION_SIZE=5000
ARBITRAGE_MAX_CAPITAL_LOCK_DAYS=30
ARBITRAGE_MIN_LIQUIDITY_SCORE=0.5
```

---

## 🎯 Trading Rules

### When to Trade ✅
- Differential >12% (preferably 15%+)
- High liquidity (>$10k/day volume)
- Short resolution (<30 days)
- Clean, verified market match
- Low slippage expected (<3%)

### When NOT to Trade ❌
- Differential <11%
- Low liquidity (<$5k/day)
- Long resolution (>90 days)
- Unverified market match
- High slippage risk (>5%)
- News/event uncertainty

---

## 🛠️ Troubleshooting

### No Opportunities Detected
1. Check verified matches: `SELECT COUNT(*) FROM cross_platform_markets WHERE verification_status = 'verified';`
2. Lower threshold: Set `ARBITRAGE_MIN_NET_PROFIT=0.02`
3. Check Kalshi API: `curl https://api.elections.kalshi.com/v1/markets`

### High Costs
1. Increase position size ($1k-$5k optimal)
2. Avoid low-liquidity markets
3. Keep capital on both platforms (no bridge)
4. Target faster resolutions (<30 days)

### Module Not Found
```bash
pip install fuzzywuzzy python-Levenshtein
pip install -e .
```

### Database Errors
```bash
# Check connection
psql $DATABASE_URL -c "SELECT NOW();"

# Verify TimescaleDB
psql $DATABASE_URL -c "SELECT * FROM pg_extension WHERE extname = 'timescaledb';"

# Re-run migrations
psql $DATABASE_URL -f migrations/030_enhance_cross_platform_matches.sql
```

---

## 📚 Documentation Links

- **Full Guide**: `docs/CROSS_PLATFORM_ARBITRAGE_GUIDE.md` (70 pages)
- **Status**: `CROSS_PLATFORM_ARBITRAGE_STATUS.md`
- **Research**: `docs/CROSS_PLATFORM_ARBITRAGE_RESEARCH.md`
- **Implementation**: `CROSS_PLATFORM_ARBITRAGE_IMPLEMENTATION_COMPLETE.md`

---

## 🔐 Risk Controls

### Position Limits
- **Max per trade**: $5,000 (default)
- **Max per market**: $10,000
- **Max total exposure**: $50,000

### Quality Filters
- **Min net profit**: 3%
- **Min liquidity**: 0.3 score
- **Max capital lock**: 90 days
- **Max slippage**: 5%

### Circuit Breakers
- Stop if API fails 5+ times
- Stop if no opportunities for 6+ hours
- Stop if execution success <50%
- Alert if costs spike >15%

---

## 📞 Quick Help

### Common Questions

**Q: Why no opportunities?**  
A: Market differentials likely <11%. Normal. Wait for volatility.

**Q: How often to check?**  
A: Every 60 seconds is optimal balance of cost vs responsiveness.

**Q: Best trade size?**  
A: $1k-$5k gives best risk-adjusted returns.

**Q: How to verify matches?**  
A: Use `/api/cross-platform/matches/pending` endpoint and manually review.

**Q: When to execute?**  
A: When net profit >3% AND high confidence (>0.8).

---

## 💡 Pro Tips

1. **Keep capital on both platforms** - Avoid $5 bridge cost
2. **Target 15-20% differentials** - Best risk/reward
3. **Verify matches manually** - Prevents costly errors
4. **Start small** - Test with $500-$1k positions
5. **Monitor execution time** - Aim for <5 minutes
6. **Check liquidity** - Need deep books for large trades
7. **Watch news** - Market-moving events affect differentials
8. **Log everything** - Review trades to optimize strategy

---

## 🎓 Success Metrics

### Daily
- [ ] Service uptime >99%
- [ ] 3+ opportunities detected
- [ ] <2% false positives

### Weekly
- [ ] 1+ trade executed
- [ ] 2%+ average net profit
- [ ] <10 min avg execution time

### Monthly
- [ ] $500+ realized profit
- [ ] 70%+ execution success
- [ ] 10+ active markets

---

**Print this card and keep it handy! 📋**

Last Updated: 2026-01-19
