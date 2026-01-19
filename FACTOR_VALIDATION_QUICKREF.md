# Factor Validation System - Quick Reference 🚀

## ✅ Status: FULLY OPERATIONAL

**Migration**: ✅ Applied  
**Integration**: ✅ Complete  
**Recording**: ✅ Automatic  
**Ready**: ✅ Day 30 Validation  

---

## 📊 Quick Status Check

```sql
-- Are predictions being recorded?
SELECT COUNT(*), MAX(predicted_at) 
FROM factor_predictions;

-- Current factor performance
SELECT * FROM v_recent_factor_performance;
```

---

## 🎯 IC Interpretation

| IC | Quality | Deploy? |
|----|---------|---------|
| ≥ 0.15 | 🌟 EXCEPTIONAL | ✅ YES |
| ≥ 0.10 | ✅ STRONG | ✅ YES |
| ≥ 0.05 | ✓ SIGNIFICANT | ✅ YES |
| ≥ 0.03 | ⚠️ MARGINAL | WATCH |
| < 0.03 | ❌ WEAK | NO |

**Rule**: IC ≥ 0.05 AND p < 0.05 = **PASS** ✅

---

## 🔄 Workflow

```
1. PREDICT → TradePlanner records factors automatically
2. RESOLVE → Call handle_market_resolution()
3. VALIDATE → Run update_all_factor_performance() (Day 30+)
4. MONITOR → Check factor health weekly
```

---

## 💻 Code Snippets

### Check Factor Health
```python
from polytrader.analytics.factors import FactorOutcomeValidator

async with db.session() as session:
    validator = FactorOutcomeValidator(session)
    health = await validator.check_factor_health()
    print(health)
```

### Handle Market Resolution
```python
from polytrader.analytics.factors import handle_market_resolution

await handle_market_resolution(
    session=session,
    market_id="market_123",
    resolved_outcome_id="outcome_456"
)
```

### Weekly IC Update
```python
await validator.update_all_factor_performance()
summary = await validator.get_factor_performance_summary()
```

---

## 📅 Timeline

- **Week 1**: Recording predictions ✅
- **Day 30**: First IC calculation 🎯
- **Day 60+**: Weekly monitoring 📊

---

## 🎯 Expected Results (Day 30)

| Factor | Expected IC |
|--------|-------------|
| Smart Money | 0.08-0.12 ✅ |
| Sentiment Divergence | 0.06-0.10 ✅ |
| Crowding Risk | 0.05-0.08 ✅ |
| Tier Performance | 0.07-0.11 ✅ |

---

## 📚 Docs

- `MIGRATION_INTEGRATION_COMPLETE.md` - Full guide
- `FACTOR_VALIDATION_SUCCESS.md` - Success summary
- `FACTOR_VALIDATION_IMPLEMENTATION_COMPLETE.md` - Technical details

---

**🎉 System is OPERATIONAL and collecting data!**
