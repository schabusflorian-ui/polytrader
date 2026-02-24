# Post-Deployment Validation Steps

**Status:** Fix deployed to git (commit 622143f), awaiting Railway deployment completion

**Date:** 2026-02-24
**Deployed commit:** 622143f - fix(db): correct portfolio_correlations constraint and add diagnostics

---

## Current State

### ✅ Completed

1. **Root cause identified**
   - Migration 081 had wrong constraint columns (`calculation_timestamp` instead of `lookback_hours`)
   - Caused ~500k duplicate entries
   - Correlation storage stopped 33 days ago
   - Database retrieval fails → singular matrices → constant 0.5 in logs

2. **Fix implemented and pushed**
   - Fixed migration 081 constraint columns
   - Added duplicate cleanup step
   - Split migration 080 (indexes only)
   - Created diagnostic scripts
   - Committed and pushed to main branch

3. **Validation tools created**
   - [scripts/diagnostic/check_correlation_table.py](scripts/diagnostic/check_correlation_table.py)
   - [scripts/diagnostic/check_correlation_migrations.py](scripts/diagnostic/check_correlation_migrations.py)
   - [scripts/diagnostic/validate_correlation_fix.py](scripts/diagnostic/validate_correlation_fix.py)

### ⏳ Pending

4. **Railway deployment**
   - Auto-triggered on git push
   - Migrations 080/081 will apply during deployment
   - Expected duration: 5-10 minutes

5. **Post-deployment validation** (see steps below)

---

## Immediate Validation (Within 5 Minutes of Deployment)

### Step 1: Verify Migrations Applied

**Command:**
```bash
python scripts/diagnostic/check_correlation_migrations.py
```

**Expected output:**
```
✓ 024_add_portfolio_correlation.sql
✓ 080_add_portfolio_correlation_constraint.sql
✓ 081_fix_portfolio_correlation_constraint.sql
✓ Constraint 'uq_portfolio_correlation' exists
✓ Constraint columns: position_id_1, position_id_2, lookback_hours
```

**If migrations not applied:**
- Check Railway logs: `railway logs | grep -E "(migration|error)"`
- Migration files may need manual application
- Check PostgreSQL logs for errors

---

### Step 2: Verify Duplicate Cleanup

**Command:**
```bash
python scripts/diagnostic/check_correlation_table.py
```

**Expected output:**
```
Total rows:          ~500,000 (down from 999,000)
Duplicates found:    0 (was 499,500)
```

**If duplicates still exist:**
- Migration 081 cleanup step may have failed
- Check logs for PL/pgSQL errors
- May need manual cleanup

---

### Step 3: Run Full Validation

**Command:**
```bash
python scripts/diagnostic/validate_correlation_fix.py
```

**Expected results:**
- ✅ migrations_applied
- ✅ constraint_correct
- ✅ duplicates_cleaned
- ✅ indexes_created
- ⏳ fresh_data_exists (will pass within 1 hour)

---

## Short-Term Validation (Within 1 Hour)

### Step 4: Verify Correlation Storage Resumed

**Command:**
```bash
python scripts/diagnostic/check_correlation_table.py
```

**Expected output:**
```
Fresh (1h):          > 0  (NEW DATA!)
Fresh (24h):         > 100
Newest correlation:  < 1 hour old
```

**What to look for:**
- New correlations being written
- `calculation_timestamp` values within last hour
- No more duplicates accumulating

---

### Step 5: Check Database Retrieval Working

**Railway logs command:**
```bash
railway logs | grep "using_db_correlations" | tail -20
```

**Expected:** Should start appearing regularly (every few minutes)

**If NOT appearing:**
- Correlation calculation may not be running
- Check for "db_correlation_fallback" errors in logs
- Verify database connection working

---

### Step 6: Monitor Singular Matrix Frequency

**Railway logs command:**
```bash
railway logs | grep "covariance_matrix_singular_in_scipy" | wc -l
```

**Expected:** Frequency should decrease from ~100% to <30%

**Baseline:** Before fix = every optimization (100%)
**Target:** After fix = <30% (depends on actual portfolio correlations)

**Trend to watch:**
```bash
# Count occurrences in last 100 log entries
railway logs | tail -100 | grep "covariance_matrix_singular_in_scipy" | wc -l

# Should show decreasing trend over time
```

---

### Step 7: Verify avg_correlation Variation

**Railway logs command:**
```bash
railway logs | grep "correlation_penalty_applied" | jq '.attributes.avg_correlation' | sort | uniq
```

**Expected:** Should show variety, NOT just 0.5

**Before fix:**
```
0.5
0.5
0.5
```

**After fix:**
```
0.3
0.45
0.52
0.67
0.71
```

---

## Medium-Term Validation (Within 24 Hours)

### Step 8: Analyze Correlation Distribution

**SQL query:**
```sql
SELECT
    CASE
        WHEN ABS(correlation) < 0.3 THEN 'low (<0.3)'
        WHEN ABS(correlation) < 0.5 THEN 'medium (0.3-0.5)'
        WHEN ABS(correlation) < 0.7 THEN 'high (0.5-0.7)'
        ELSE 'very_high (>0.7)'
    END as bucket,
    COUNT(*) as count,
    AVG(correlation) as avg
FROM portfolio_correlations
WHERE calculation_timestamp > NOW() - INTERVAL '24 hours'
GROUP BY bucket
ORDER BY bucket;
```

**Expected:** Variety across buckets, not clustering in one area

**Healthy distribution:**
```
low (<0.3)        120 rows   avg=0.22
medium (0.3-0.5)   80 rows   avg=0.38
high (0.5-0.7)     45 rows   avg=0.61
very_high (>0.7)   15 rows   avg=0.82
```

**Problematic distribution:**
```
low (<0.3)          5 rows   avg=0.25
medium (0.3-0.5)    5 rows   avg=0.40
high (0.5-0.7)    240 rows   avg=0.50  ← CLUSTERING AT 0.5
very_high (>0.7)   10 rows   avg=0.75
```

If clustering at 0.5 persists: Still using defaults, price-based correlation may not be working

---

### Step 9: Verify Kelly Fraction Variation

**Railway logs command:**
```bash
railway logs | grep "correlation_penalty_applied" | jq '{
  total_before: .attributes.total_before_penalty,
  total_after: .attributes.total_after_penalty,
  avg_corr: .attributes.avg_correlation,
  reduction_pct: .attributes.reduction_pct
}'
```

**Expected:** Values should vary based on market conditions

**Before fix (constant):**
```json
{
  "total_before": 0.4947510447510447,
  "total_after": 0.3498418187425928,
  "avg_corr": 0.5,
  "reduction_pct": 29.28932188134524
}
```

**After fix (varying):**
```json
{
  "total_before": 0.38,
  "total_after": 0.29,
  "avg_corr": 0.32,
  "reduction_pct": 23.7
}
{
  "total_before": 0.52,
  "total_after": 0.35,
  "avg_corr": 0.67,
  "reduction_pct": 32.7
}
```

---

## Troubleshooting

### If Migrations Don't Apply

**Check:**
```bash
railway logs | grep -E "(migration|080|081|error)" | tail -50
```

**Common issues:**
1. PostgreSQL errors in migration SQL
2. Duplicate cleanup taking too long
3. Constraint conflicts

**Resolution:**
- Check specific error messages
- May need to apply migrations manually via psql
- Contact for debugging if errors persist

---

### If Fresh Data Doesn't Appear

**Possible causes:**
1. Correlation calculation not running
2. Database connection issues
3. Repository bulk insert failing

**Check:**
```bash
railway logs | grep -E "(correlation_storage|db_correlation|error)"
```

**Resolution:**
- Verify background services started
- Check for database connection errors
- Review correlation calculation logs

---

### If Singular Matrix Frequency Doesn't Decrease

**Possible causes:**
1. Correlations ARE legitimately high (portfolio design)
2. Still using category defaults (price data issues)
3. OHLCV data pipeline broken

**Investigation:**
```bash
# Check actual correlation values
python scripts/diagnostic/check_correlation_table.py

# Check if using database correlations
railway logs | grep "using_db_correlations"

# Check portfolio composition
railway logs | grep "active_positions"
```

**Resolution:**
- If correlations legitimately high: Accept singular matrices as expected
- If using defaults: Investigate price data pipeline
- If price data missing: Check Agent 11 OHLCV collection

---

## Success Criteria Summary

| Metric | Before Fix | Target After Fix | Validation |
|--------|------------|------------------|------------|
| Migrations applied | 1/3 (024 only) | 3/3 (024, 080, 081) | Step 1 |
| Duplicate entries | 499,500 | 0 | Step 2 |
| Fresh data (24h) | 0 rows | >100 rows | Step 4 |
| DB retrieval logs | Never | Regular | Step 5 |
| Singular matrix % | 100% | <30% | Step 6 |
| avg_correlation | Always 0.5 | Varies | Step 7 |
| Correlation spread | N/A | Distributed | Step 8 |
| Kelly fractions | Constant | Varies | Step 9 |

---

## Rollback Plan

If critical issues arise:

```sql
-- Manual rollback (if needed)
BEGIN;

-- Drop new constraint
ALTER TABLE portfolio_correlations
DROP CONSTRAINT IF EXISTS uq_portfolio_correlation;

-- Recreate old constraint (restores functionality, but brings back bug)
ALTER TABLE portfolio_correlations
ADD CONSTRAINT portfolio_correlations_position_id_1_position_id_2_calculat_key
UNIQUE (position_id_1, position_id_2, calculation_timestamp);

COMMIT;
```

**Warning:** This brings back the original bug. Only use in emergency.

---

## Next Actions

**Immediate (you):**
1. Wait ~10 minutes for Railway deployment to complete
2. Run validation scripts (Steps 1-3)
3. Report results

**Short-term (within 1 hour):**
4. Check for fresh correlations (Step 4)
5. Monitor database retrieval (Step 5)
6. Track singular matrix frequency (Step 6)

**Medium-term (within 24 hours):**
7. Analyze correlation distribution (Step 8)
8. Verify Kelly fraction variation (Step 9)
9. Consider Phase 5: Log level adjustments (optional)

---

## Documentation

- **Root cause report:** [CORRELATION_PENALTY_ROOT_CAUSE_FIX.md](CORRELATION_PENALTY_ROOT_CAUSE_FIX.md)
- **Investigation plan:** [.claude/plans/snuggly-meandering-rivest.md](.claude/plans/snuggly-meandering-rivest.md)
- **Git commit:** 622143f - fix(db): correct portfolio_correlations constraint and add diagnostics

---

**Last updated:** 2026-02-24 14:25 UTC
**Status:** Awaiting Railway deployment completion
