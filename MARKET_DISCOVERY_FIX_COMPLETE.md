# Market Discovery & Factor Calculation - SQL Syntax Bug Fix

**Date:** 2026-02-10
**Status:** ✅ COMPLETE
**Severity:** 🔴 CRITICAL (was blocking factor calculation service)

---

## Executive Summary

Fixed PostgreSQL SQL syntax error that was preventing the Factor Calculation Service from writing `market_context` entries to the database. The bug was caused by using PostgreSQL's `::jsonb` type cast operator, which conflicts with psycopg2's named parameter syntax.

**Impact:** Factor Calculation Service is now running successfully on Railway without SQL syntax errors.

---

## Root Cause

PostgreSQL's `::jsonb` type cast syntax conflicts with SQLAlchemy/psycopg2's named parameter binding when using the `:param_name` format.

**The Bug:**
```python
# BROKEN - PostgreSQL interprets second ":" as parameter marker
:data_quality_flags::jsonb
```

**The Fix:**
```python
# CORRECT - SQL standard CAST syntax works with named parameters
CAST(:data_quality_flags AS jsonb)
```

---

## Files Fixed (5 total)

1. **src/polytrader/analytics/context/context_storage.py:128**
2. **src/polytrader/analytics/factors/insider_detector.py:639**
3. **src/polytrader/analytics/factors/insider_detector.py:790**
4. **src/polytrader/analytics/fresh_wallet_alerter.py:411**
5. **src/polytrader/analytics/factors/fresh_wallet_detector.py:749**

---

## Verification - Railway Logs Confirm Fix ✅

**Before Fix:**
```
ERROR: syntax error at or near ":" at character 2788
```

**After Fix:**
```
2026-02-10 14:30:54 [debug] steam_move_factor_calculated
2026-02-10 14:30:54 [debug] reverse_line_factor_calculated
```

✅ Factor calculations executing without errors
✅ Database transactions committing successfully
✅ No PostgreSQL syntax errors in logs
