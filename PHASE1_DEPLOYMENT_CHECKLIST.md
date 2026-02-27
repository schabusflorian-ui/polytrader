# Phase 1 Production Deployment Checklist

**Date**: February 24, 2026
**Deployment Target**: Railway Production
**Critical Safety Fixes**: 5 issues

---

## PRE-DEPLOYMENT CHECKLIST

### ✅ Code Changes
- [x] Issue 1: Account race condition fix implemented
- [x] Issue 2: Kill switch actions implemented
- [x] Issue 3: Idempotency database-backed
- [x] Issue 4: Async/sync mixing fixed
- [x] Issue 5: Minor bugs fixed
- [x] All tests passing locally (17/20, 3 skipped due to schema)

### ✅ Database Migration
- [ ] Migration 085 reviewed and tested locally
- [ ] Backup taken before migration
- [ ] Migration script is idempotent (safe to re-run)

### ✅ Environment Configuration
- [ ] `ENVIRONMENT=production` set in Railway
- [ ] `DATABASE_URL` verified
- [ ] Health check URL configured

### ✅ Monitoring & Alerts
- [ ] Production validation script tested
- [ ] Monitoring script configured
- [ ] Alert channels (Slack/Email) verified

---

## DEPLOYMENT STEPS

### Step 1: Pre-Deployment Backup ⚠️ CRITICAL
```bash
# Take database backup before deployment
railway run pg_dump $DATABASE_URL > backup_before_phase1_$(date +%Y%m%d_%H%M%S).dump
```

**Status**: [ ] Complete
**Backup Location**: ______________________
**Backup Size**: ______________________

---

### Step 2: Deploy Code Changes
```bash
# Commit all changes
git add .
git commit -m "feat: Phase 1 critical safety fixes

- Fix account balance race condition (row-level locking)
- Implement kill switch actions
- Make idempotency database-backed by default
- Fix async/sync mixing in alert delivery
- Fix minor bugs (unreachable code, missing stats key)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"

# Push to Railway
git push origin main
```

**Status**: [ ] Complete
**Commit SHA**: ______________________
**Deploy Time**: ______________________

---

### Step 3: Apply Database Migration
```bash
# Run migration 085 in production
railway run python3 -m alembic upgrade head

# Or manually:
railway run python3 << 'PYTHON'
from sqlalchemy import create_engine, text
import os

engine = create_engine(os.getenv("DATABASE_URL"))

with open('migrations/085_add_kill_switch_action_columns.sql', 'r') as f:
    sql = f.read()

with engine.connect() as conn:
    # Execute migration
    for statement in sql.split(';'):
        if statement.strip():
            conn.execute(text(statement))
    conn.commit()

print("Migration 085 applied successfully")
PYTHON
```

**Status**: [ ] Complete
**Migration Time**: ______________________

---

### Step 4: Verify Environment Configuration
```bash
# Check environment variables
railway run env | grep ENVIRONMENT
railway run env | grep DATABASE_URL
```

**Expected**:
- `ENVIRONMENT=production`
- `DATABASE_URL=postgresql://...`

**Status**: [ ] Complete

---

### Step 5: Run Production Validation
```bash
# Run validation script
railway run bash scripts/validate_phase1_production.sh
```

**Expected Output**: All checks passing (10/10)

**Status**: [ ] Complete
**Validation Results**: ______________________

---

### Step 6: Start Production Monitoring
```bash
# Run monitoring script once to verify
railway run python3 scripts/monitor_phase1_production.py --once

# Or start continuous monitoring (separate terminal)
railway run python3 scripts/monitor_phase1_production.py --interval 60
```

**Status**: [ ] Complete
**Monitoring Started**: ______________________

---

### Step 7: Smoke Testing

#### Test 1: Account Balance Updates (Critical)
```bash
# Check that account updates are working
railway run python3 << 'PYTHON'
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import AccountRepository
from decimal import Decimal

database = get_database()

with database.session() as session:
    repo = AccountRepository(session)

    # Get account with lock
    account = repo.get("default_account", for_update=True)
    if account:
        initial_cash = account.cash
        print(f"✅ Account balance: ${initial_cash}")
        print("✅ Row-level locking available")
    else:
        print("⚠️  No default account found")
PYTHON
```

**Status**: [ ] Complete

#### Test 2: Kill Switch State
```bash
# Check kill switch
railway run python3 << 'PYTHON'
from polytrader.orchestration.kill_switch import get_kill_switch

kill_switch = get_kill_switch()
state = kill_switch.get_state()

print(f"Kill Switch Active: {state.is_active}")
print(f"Signal Generation Stopped: {state.signal_generation_stopped}")
print(f"Pending Orders Cancelled: {state.pending_orders_cancelled}")

if state.is_active:
    print("⚠️  WARNING: Kill switch is active!")
else:
    print("✅ Kill switch ready")
PYTHON
```

**Status**: [ ] Complete

#### Test 3: Idempotency Configuration
```bash
# Check idempotency
railway run python3 << 'PYTHON'
import os
os.environ["ENVIRONMENT"] = "production"

from polytrader.core.idempotency import get_idempotency_store, DatabaseIdempotencyStore
from polytrader.data.storage import get_database

database = get_database()
store = get_idempotency_store(database=database)

if isinstance(store, DatabaseIdempotencyStore):
    print("✅ Idempotency is database-backed")
else:
    print(f"❌ CRITICAL: Idempotency is {type(store).__name__}")
PYTHON
```

**Status**: [ ] Complete

---

### Step 8: Monitor for 1 Hour

**Monitor for**:
- [ ] No account balance inconsistencies
- [ ] No duplicate orders
- [ ] No event loop blocking
- [ ] No database connection errors
- [ ] P99 latency <10ms for account updates

**Monitoring Period**: ______ to ______
**Issues Found**: ______________________

---

## POST-DEPLOYMENT VALIDATION

### Performance Metrics
- [ ] P99 latency <10ms for account updates
- [ ] Zero lost account updates
- [ ] Zero duplicate orders
- [ ] Event loop not blocked
- [ ] Connection pool stable

### Health Checks
- [ ] `/health/live` endpoint responding
- [ ] All background services running
- [ ] Database connection stable
- [ ] No critical errors in logs

---

## ROLLBACK PLAN (If Needed)

### Rollback Triggers
- Account balance inconsistencies detected
- P99 latency >50ms
- Database deadlocks
- Critical errors in production

### Rollback Steps
```bash
# 1. Revert code deployment
git revert <commit_sha>
git push origin main

# 2. Restore database backup (if migration caused issues)
railway run psql $DATABASE_URL < backup_before_phase1_*.dump

# 3. Verify rollback
railway run bash scripts/validate_phase1_production.sh
```

**Rollback Needed**: [ ] Yes [ ] No
**Rollback Reason**: ______________________
**Rollback Completed**: ______________________

---

## SIGN-OFF

### Deployment Team
- **Deployed By**: ______________________
- **Reviewed By**: ______________________
- **Date**: ______________________

### Validation Results
- **All Checks Passed**: [ ] Yes [ ] No
- **Production Ready**: [ ] Yes [ ] No
- **Issues Found**: ______________________

### Final Approval
- **Approved By**: ______________________
- **Approval Date**: ______________________
- **Comments**: ______________________

---

## NEXT STEPS

### Immediate (Day 1)
- [ ] Monitor production for 24 hours
- [ ] Track P99 latency for account updates
- [ ] Watch for any errors in logs
- [ ] Verify zero duplicate orders

### Short-term (Week 1)
- [ ] Complete 7-day paper trading validation
- [ ] Track all Phase 1 metrics
- [ ] Address any issues found
- [ ] Prepare for Phase 2 (infrastructure improvements)

### Long-term (Week 2-3)
- [ ] Implement Phase 2 improvements (optional)
- [ ] Run canary deployment with 1 agent
- [ ] Gradual rollout to all agents
- [ ] Full production deployment

---

**Deployment Status**: [ ] NOT STARTED [ ] IN PROGRESS [ ] COMPLETE [ ] ROLLED BACK
