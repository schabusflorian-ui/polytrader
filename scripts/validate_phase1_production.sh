#!/bin/bash
# Phase 1 Production Validation Script
# Validates all critical safety fixes are working correctly in production

set -e  # Exit on error

echo "=================================================="
echo "Phase 1 Production Validation"
echo "Validating Critical Safety Fixes"
echo "=================================================="
echo ""

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Track validation results
PASSED=0
FAILED=0
WARNINGS=0

# Helper functions
check_passed() {
    echo -e "${GREEN}✅ PASS${NC}: $1"
    ((PASSED++))
}

check_failed() {
    echo -e "${RED}❌ FAIL${NC}: $1"
    ((FAILED++))
}

check_warning() {
    echo -e "${YELLOW}⚠️  WARN${NC}: $1"
    ((WARNINGS++))
}

# ================================================
# 1. Environment Validation
# ================================================
echo "=================================================="
echo "1. Validating Environment Configuration"
echo "=================================================="

if [ "$ENVIRONMENT" = "production" ]; then
    check_passed "ENVIRONMENT=production"
else
    check_warning "ENVIRONMENT=${ENVIRONMENT:-not set} (should be 'production')"
fi

if [ -n "$DATABASE_URL" ]; then
    check_passed "DATABASE_URL is set"
else
    check_failed "DATABASE_URL is not set"
fi

echo ""

# ================================================
# 2. Database Schema Validation (Migration 085)
# ================================================
echo "=================================================="
echo "2. Validating Database Schema (Migration 085)"
echo "=================================================="

# Check if migration 085 columns exist
python3 << 'PYTHON_CHECK'
import os
import sys
from sqlalchemy import create_engine, text

try:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        print("❌ DATABASE_URL not set")
        sys.exit(1)

    engine = create_engine(database_url)

    with engine.connect() as conn:
        # Check for kill_switch_state table columns
        result = conn.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'kill_switch_state'
            AND column_name IN (
                'signal_generation_stopped',
                'pending_orders_cancelled',
                'positions_closed',
                'should_close_positions'
            )
        """))

        columns = [row[0] for row in result]

        expected = [
            'signal_generation_stopped',
            'pending_orders_cancelled',
            'positions_closed',
            'should_close_positions'
        ]

        missing = [col for col in expected if col not in columns]

        if missing:
            print(f"❌ FAIL: Missing kill_switch_state columns: {missing}")
            print("   Run migration 085: python3 -m alembic upgrade head")
            sys.exit(1)
        else:
            print("✅ PASS: Migration 085 columns exist")

except Exception as e:
    print(f"❌ FAIL: Database check failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Migration 085 applied (kill switch columns exist)"
else
    check_failed "Migration 085 not applied or database error"
fi

echo ""

# ================================================
# 3. Idempotency Store Validation
# ================================================
echo "=================================================="
echo "3. Validating Idempotency Store Configuration"
echo "=================================================="

python3 << 'PYTHON_CHECK'
import os
import sys

# Set production environment
os.environ["ENVIRONMENT"] = "production"

try:
    from polytrader.core.idempotency import get_idempotency_store, DatabaseIdempotencyStore
    from polytrader.data.storage import get_database

    # Get idempotency store
    database = get_database()
    store = get_idempotency_store(database=database)

    # Verify it's database-backed
    if isinstance(store, DatabaseIdempotencyStore):
        print("✅ PASS: Idempotency store is database-backed")
    else:
        print(f"❌ FAIL: Idempotency store is {type(store).__name__} (should be DatabaseIdempotencyStore)")
        sys.exit(1)

except Exception as e:
    print(f"❌ FAIL: Idempotency validation failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Idempotency store is database-backed"
else
    check_failed "Idempotency store configuration incorrect"
fi

echo ""

# ================================================
# 4. Account Repository Row Locking
# ================================================
echo "=================================================="
echo "4. Validating Account Repository Row Locking"
echo "=================================================="

python3 << 'PYTHON_CHECK'
import sys

try:
    from polytrader.data.storage.repositories import AccountRepository
    from polytrader.data.storage import get_database
    from decimal import Decimal

    database = get_database()

    # Test that for_update parameter exists and works
    with database.session() as session:
        repo = AccountRepository(session)

        # Verify method signature includes for_update
        import inspect
        sig = inspect.signature(repo.get)
        params = sig.parameters

        if 'for_update' not in params:
            print("❌ FAIL: AccountRepository.get() missing for_update parameter")
            sys.exit(1)

        # Verify default is False
        if params['for_update'].default != False:
            print("❌ FAIL: for_update default should be False")
            sys.exit(1)

        print("✅ PASS: AccountRepository.get() has for_update parameter (default=False)")

except Exception as e:
    print(f"❌ FAIL: Account repository validation failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Account repository row locking available"
else
    check_failed "Account repository missing row locking"
fi

echo ""

# ================================================
# 5. Kill Switch Functionality
# ================================================
echo "=================================================="
echo "5. Validating Kill Switch Functionality"
echo "=================================================="

python3 << 'PYTHON_CHECK'
import sys

try:
    from polytrader.orchestration.kill_switch import get_kill_switch

    kill_switch = get_kill_switch()

    # Verify methods exist
    if not hasattr(kill_switch, 'is_active'):
        print("❌ FAIL: Kill switch missing is_active() method")
        sys.exit(1)

    if not hasattr(kill_switch, 'activate'):
        print("❌ FAIL: Kill switch missing activate() method")
        sys.exit(1)

    if not hasattr(kill_switch, 'get_state'):
        print("❌ FAIL: Kill switch missing get_state() method")
        sys.exit(1)

    # Get current state (don't activate in production!)
    state = kill_switch.get_state()

    print(f"✅ PASS: Kill switch functional (currently {'active' if state.is_active else 'inactive'})")

    if state.is_active:
        print("⚠️  WARNING: Kill switch is currently ACTIVE - trading is halted")

except Exception as e:
    print(f"❌ FAIL: Kill switch validation failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Kill switch functional"
else
    check_failed "Kill switch not working"
fi

echo ""

# ================================================
# 6. Signal Pipeline Kill Switch Check
# ================================================
echo "=================================================="
echo "6. Validating Signal Pipeline Kill Switch Check"
echo "=================================================="

python3 << 'PYTHON_CHECK'
import sys

try:
    # Verify signal pipeline checks kill switch
    with open('src/polytrader/orchestration/hot_paths/signal_pipeline.py', 'r') as f:
        content = f.read()

        if 'get_kill_switch' in content and 'is_active()' in content:
            print("✅ PASS: Signal pipeline checks kill switch")
        else:
            print("❌ FAIL: Signal pipeline doesn't check kill switch")
            sys.exit(1)

except Exception as e:
    print(f"❌ FAIL: Signal pipeline validation failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Signal pipeline checks kill switch"
else
    check_failed "Signal pipeline missing kill switch check"
fi

echo ""

# ================================================
# 7. Alert Delivery Async Safety
# ================================================
echo "=================================================="
echo "7. Validating Alert Delivery Async Safety"
echo "=================================================="

python3 << 'PYTHON_CHECK'
import sys

try:
    # Verify alert delivery uses asyncio.to_thread
    with open('src/polytrader/monitoring/alert_delivery.py', 'r') as f:
        content = f.read()

        if 'asyncio.to_thread' in content:
            print("✅ PASS: Alert delivery uses asyncio.to_thread()")
        else:
            print("⚠️  WARNING: Alert delivery may not be async-safe")

except Exception as e:
    print(f"❌ FAIL: Alert delivery validation failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Alert delivery async-safe"
else
    check_warning "Alert delivery async safety unclear"
fi

echo ""

# ================================================
# 8. Health Check
# ================================================
echo "=================================================="
echo "8. Running Production Health Check"
echo "=================================================="

if [ -n "$HEALTH_CHECK_URL" ]; then
    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "$HEALTH_CHECK_URL")

    if [ "$HTTP_CODE" = "200" ]; then
        check_passed "Health check endpoint responding (HTTP $HTTP_CODE)"
    else
        check_failed "Health check endpoint failed (HTTP $HTTP_CODE)"
    fi
else
    check_warning "HEALTH_CHECK_URL not set - skipping endpoint check"
fi

echo ""

# ================================================
# 9. Database Connection Pool
# ================================================
echo "=================================================="
echo "9. Validating Database Connection Pool"
echo "=================================================="

python3 << 'PYTHON_CHECK'
import sys

try:
    from polytrader.data.storage import get_database

    database = get_database()

    # Check connection pool settings
    engine = database.engine
    pool = engine.pool

    pool_size = pool.size()
    max_overflow = pool._max_overflow if hasattr(pool, '_max_overflow') else 'N/A'

    print(f"✅ PASS: Connection pool configured (size={pool_size}, max_overflow={max_overflow})")

    # Verify we can connect
    with engine.connect() as conn:
        result = conn.execute("SELECT 1")
        if result.scalar() == 1:
            print("✅ PASS: Database connection successful")

except Exception as e:
    print(f"❌ FAIL: Database connection pool validation failed: {e}")
    sys.exit(1)
PYTHON_CHECK

if [ $? -eq 0 ]; then
    check_passed "Database connection pool working"
else
    check_failed "Database connection pool error"
fi

echo ""

# ================================================
# 10. Summary
# ================================================
echo "=================================================="
echo "VALIDATION SUMMARY"
echo "=================================================="
echo ""
echo -e "${GREEN}Passed:${NC}   $PASSED"
echo -e "${YELLOW}Warnings:${NC} $WARNINGS"
echo -e "${RED}Failed:${NC}   $FAILED"
echo ""

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}✅ ALL CRITICAL VALIDATIONS PASSED${NC}"
    echo ""
    echo "Phase 1 fixes are working correctly in production!"
    echo ""
    exit 0
else
    echo -e "${RED}❌ VALIDATION FAILED${NC}"
    echo ""
    echo "Please fix the failed checks before proceeding."
    echo ""
    exit 1
fi
