# Production Monitoring Guide - Advanced Correlation Features

**Status**: ✅ Ready for Production  
**Date**: 2026-01-18

---

## 🎯 Quick Start

### Run Validation Suite
```bash
python3 scripts/production_validation_suite.py
```

### Monitor Logs
```bash
# Make monitoring script executable
chmod +x MONITORING_QUERIES.sh

# Run monitoring queries
./MONITORING_QUERIES.sh
```

---

## 📊 Key Metrics to Monitor

### 1. Systemic Risk Warnings

**What to Monitor**:
```bash
grep "systemically_important_market" /var/log/polytrader.log
```

**What It Means**:
- A market has high systemic importance (> threshold)
- Failure of this market could trigger contagion
- System will log warning but continue

**Action Required**:
- Review the market
- Consider reducing position size manually if concerned
- Monitor for clustering of important markets

**Example Log**:
```
2026-01-18 [warning] systemically_important_market market_id=trump-2024 importance=0.18 threshold=0.15
```

---

### 2. High Contagion Risk

**What to Monitor**:
```bash
grep "high_contagion_risk" /var/log/polytrader.log
```

**What It Means**:
- A market has high contagion potential (> threshold)
- **System automatically reduces position by 30%**
- Prevents cascade failures

**Action Required**:
- ✅ No action needed - system handles automatically
- Review logs to understand which markets trigger this
- Consider if threshold needs tuning

**Example Log**:
```
2026-01-18 [warning] high_contagion_risk_detected market_id=trump-2024 contagion_score=0.85 position_reduced=true
```

---

### 3. Position Reductions

**What to Monitor**:
```bash
grep "position_reduced_systemic_risk" /var/log/polytrader.log
```

**What It Means**:
- System reduced a position due to systemic risk
- Original Kelly size was too large given correlations
- Portfolio variance would have exceeded limit

**Action Required**:
- ✅ No action needed - working as designed
- Track frequency of reductions
- If > 50% of positions reduced, consider tuning thresholds

**Example Log**:
```
2026-01-18 [info] position_reduced_systemic_risk market_id=trump-2024 original_kelly=0.10 final_kelly=0.07 reason=high_contagion
```

---

### 4. Correlation Matrix Updates

**What to Monitor**:
```bash
grep "correlation_matrix_updated" /var/log/polytrader.log
```

**What It Means**:
- Correlation matrix was recalculated
- Should happen hourly (or per config)
- Ensures correlations stay current

**Action Required**:
- ✅ No action needed - routine update
- If updates stop, check correlation service
- Review correlation changes over time

**Example Log**:
```
2026-01-18 [info] correlation_matrix_updated num_markets=45 avg_correlation=0.42 update_duration_ms=234
```

---

### 5. Correlation Arbitrage Opportunities

**What to Monitor**:
```bash
grep "correlation_arbitrage_opportunity" /var/log/polytrader.log
```

**What It Means**:
- System detected a mispriced correlation
- Potential arbitrage opportunity
- Signal generated for trading

**Action Required**:
- Review opportunity details
- Verify mispricing is real (not data error)
- Track profitability of arbitrage trades

**Example Log**:
```
2026-01-18 [info] correlation_arbitrage_opportunity market_a=trump-2024 market_b=gop-house signal=BUY_BOTH mispricing=0.08 confidence=0.75
```

---

### 6. Network Fragility

**What to Monitor**:
```bash
grep "high_network_fragility" /var/log/polytrader.log
```

**What It Means**:
- Portfolio network is highly interconnected
- Risk of cascade failures is elevated
- May want to reduce overall exposure

**Action Required**:
- Review portfolio composition
- Consider reducing correlated positions
- Add uncorrelated markets if possible

**Example Log**:
```
2026-01-18 [warning] high_network_fragility fragility_score=0.82 density=0.65 clustering=0.71
```

---

## 🚨 Alert Thresholds

### Critical Alerts (Immediate Action)

| Metric | Threshold | Action |
|--------|-----------|--------|
| Network Fragility | > 0.8 | Reduce correlated positions |
| Position Reductions | > 50% of orders | Tune thresholds |
| Correlation Update Failures | > 3 in a row | Check correlation service |

### Warning Alerts (Review Within 24h)

| Metric | Threshold | Action |
|--------|-----------|--------|
| Systemic Importance Warnings | > 5 per day | Review important markets |
| Arbitrage Opportunities | < 1 per week | Check arbitrage detector |
| High Contagion Risk | > 10 per day | Consider threshold tuning |

### Info Alerts (Monitor Trends)

| Metric | Threshold | Action |
|--------|-----------|--------|
| Correlation Matrix Updates | Every hour | Ensure regular updates |
| Position Reductions | 10-30% of orders | Normal operation |
| Arbitrage Opportunities | 5-10 per month | Expected rate |

---

## 📈 Performance Metrics

### Daily Checks

```bash
# Count systemic risk events
grep "high_contagion_risk" /var/log/polytrader.log | grep "$(date +%Y-%m-%d)" | wc -l

# Count position reductions
grep "position_reduced_systemic_risk" /var/log/polytrader.log | grep "$(date +%Y-%m-%d)" | wc -l

# Count arbitrage opportunities
grep "correlation_arbitrage_opportunity" /var/log/polytrader.log | grep "$(date +%Y-%m-%d)" | wc -l
```

### Weekly Analysis

```bash
# Run threshold tuning
python3 scripts/tune_correlation_thresholds.py

# Review recommendations
cat config/correlation_tuned.yaml
```

### Monthly Review

1. **Correlation Effectiveness**
   - Are position reductions preventing drawdowns?
   - Is portfolio variance staying within limits?
   - Are correlations accurate?

2. **Arbitrage Performance**
   - How many opportunities detected?
   - What's the win rate on arbitrage trades?
   - Average profit per opportunity?

3. **Systemic Risk Prevention**
   - Any cascade failures prevented?
   - False positive rate on contagion detection?
   - Threshold tuning needed?

---

## 🔧 Troubleshooting

### Issue: No Correlation Updates

**Symptoms**:
- No `correlation_matrix_updated` logs
- Correlations seem stale

**Solutions**:
1. Check correlation service is running
2. Verify database connection
3. Check for errors in correlation calculator
4. Restart correlation monitor service

### Issue: Too Many Position Reductions

**Symptoms**:
- > 50% of positions reduced
- Kelly sizes consistently scaled down

**Solutions**:
1. Run threshold tuning script
2. Increase `contagion_threshold` in config
3. Reduce `correlation_threshold` (less aggressive)
4. Review if portfolio is too concentrated

### Issue: No Arbitrage Opportunities

**Symptoms**:
- < 1 opportunity per week
- Expected 5-10 per month

**Solutions**:
1. Lower `mispricing_threshold` (currently 5%)
2. Check correlation calculations are accurate
3. Verify arbitrage detector is enabled
4. Review market coverage (need diverse markets)

### Issue: High Network Fragility

**Symptoms**:
- Fragility score > 0.8
- Many `high_network_fragility` warnings

**Solutions**:
1. Diversify portfolio (add uncorrelated markets)
2. Reduce position sizes in correlated markets
3. Review category concentration
4. Consider HRP portfolio construction (Agent 13)

---

## 📊 Dashboard Queries

### Correlation Health Dashboard

```sql
-- Average correlation by category
SELECT category, AVG(correlation) as avg_corr
FROM market_correlations
WHERE updated_at > NOW() - INTERVAL '24 hours'
GROUP BY category;

-- Highly correlated pairs
SELECT market_a, market_b, correlation
FROM market_correlations
WHERE correlation > 0.7
ORDER BY correlation DESC
LIMIT 20;

-- Systemic importance rankings
SELECT market_id, importance_score
FROM systemic_importance
WHERE calculated_at > NOW() - INTERVAL '1 hour'
ORDER BY importance_score DESC
LIMIT 10;
```

### Risk Metrics Dashboard

```sql
-- Position reductions by reason
SELECT reason, COUNT(*) as count
FROM position_adjustments
WHERE created_at > NOW() - INTERVAL '7 days'
AND adjustment_type = 'systemic_risk_reduction'
GROUP BY reason;

-- Arbitrage opportunities
SELECT DATE(detected_at) as date, COUNT(*) as opportunities
FROM arbitrage_opportunities
WHERE detected_at > NOW() - INTERVAL '30 days'
GROUP BY DATE(detected_at)
ORDER BY date;

-- Network fragility over time
SELECT DATE(calculated_at) as date, AVG(fragility_score) as avg_fragility
FROM network_metrics
WHERE calculated_at > NOW() - INTERVAL '30 days'
GROUP BY DATE(calculated_at)
ORDER BY date;
```

---

## 🎯 Success Metrics

### Week 1 Targets

- ✅ All modules importing correctly
- ✅ Correlation matrix updating hourly
- ✅ Position reductions happening (10-30% of orders)
- ✅ No critical errors in logs

### Month 1 Targets

- ✅ 5-10 arbitrage opportunities detected
- ✅ Portfolio variance staying < limit
- ✅ No cascade failures
- ✅ Drawdowns reduced by 20%+

### Quarter 1 Targets

- ✅ Drawdowns reduced by 30%+
- ✅ Arbitrage generating 2-5% annual alpha
- ✅ Systemic risk detection preventing blow-ups
- ✅ Correlation accuracy > 80%

---

## 📞 Support

### Log Locations

- **Application Logs**: `/var/log/polytrader.log`
- **Correlation Logs**: `/var/log/polytrader_correlation.log`
- **Error Logs**: `/var/log/polytrader_error.log`

### Configuration Files

- **Main Config**: `config/correlation.yaml`
- **Tuned Config**: `config/correlation_tuned.yaml`
- **Kelly Config**: `config/kelly.yaml`

### Scripts

- **Validation**: `scripts/production_validation_suite.py`
- **Threshold Tuning**: `scripts/tune_correlation_thresholds.py`
- **Monitoring Queries**: `MONITORING_QUERIES.sh`

### Documentation

- **Implementation**: `ADVANCED_CORRELATION_FEATURES_COMPLETE.md`
- **Validation**: `VALIDATION_TESTING_FINAL_REPORT.md`
- **Quick Reference**: `ADVANCED_CORRELATION_QUICKREF.md`

---

## ✅ Monitoring Checklist

### Daily
- [ ] Check for critical errors in logs
- [ ] Verify correlation updates happening
- [ ] Review position reductions
- [ ] Check for arbitrage opportunities

### Weekly
- [ ] Run threshold tuning script
- [ ] Review performance metrics
- [ ] Analyze correlation accuracy
- [ ] Check network fragility trends

### Monthly
- [ ] Full system validation
- [ ] Update thresholds if needed
- [ ] Review arbitrage profitability
- [ ] Assess drawdown reduction

---

**Last Updated**: 2026-01-18  
**Next Review**: 2026-01-25 (1 week)
