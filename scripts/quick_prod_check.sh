#!/bin/bash
# Quick Production Validation for Phase 1
# Run this locally to check Railway production status

echo "🔍 Phase 1 Production Quick Check"
echo "=================================="
echo ""

# 1. Check if changes are deployed
echo "1️⃣ Checking deployment status..."
LATEST_COMMIT=$(git log --oneline -1 | grep -E "(safety|Phase 1|account locking|kill switch)" || echo "")
if [ -n "$LATEST_COMMIT" ]; then
    echo "✅ Phase 1 commit found in recent history"
else
    echo "⚠️  Phase 1 commit not in latest (but may be deployed)"
fi
echo ""

# 2. Test database connection
echo "2️⃣ Testing database connection..."
if command -v railway &> /dev/null; then
    railway run python3 -c "
from polytrader.data.storage import get_database
db = get_database()
with db.engine.connect() as conn:
    result = conn.execute('SELECT 1').scalar()
    print('✅ Database connection: OK' if result == 1 else '❌ Database connection: FAILED')
" 2>/dev/null || echo "❌ Railway command failed"
else
    echo "⚠️  Railway CLI not installed - skipping database check"
fi
echo ""

# 3. Check migration 085
echo "3️⃣ Checking migration 085 (kill switch columns)..."
if command -v railway &> /dev/null; then
    railway run python3 -c "
from sqlalchemy import create_engine, text
import os

engine = create_engine(os.getenv('DATABASE_URL'))
with engine.connect() as conn:
    result = conn.execute(text('''
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = 'kill_switch_state'
        AND column_name IN ('signal_generation_stopped', 'pending_orders_cancelled')
    ''')).fetchall()

    if len(result) >= 2:
        print('✅ Migration 085: Applied')
    else:
        print('❌ Migration 085: NOT APPLIED - Run migration!')
" 2>/dev/null || echo "⚠️  Could not check migration"
else
    echo "⚠️  Railway CLI not installed - skipping migration check"
fi
echo ""

# 4. Check environment
echo "4️⃣ Checking environment configuration..."
if command -v railway &> /dev/null; then
    railway run python3 -c "
import os
env = os.getenv('ENVIRONMENT', 'not set')
print(f'Environment: {env}')
print('✅ ENVIRONMENT=production' if env == 'production' else '⚠️  ENVIRONMENT not set to production')
" 2>/dev/null || echo "⚠️  Could not check environment"
else
    echo "⚠️  Railway CLI not installed"
fi
echo ""

# 5. Quick health check
echo "5️⃣ Checking system health..."
if command -v railway &> /dev/null; then
    railway run python3 -c "
from polytrader.orchestration.kill_switch import get_kill_switch

ks = get_kill_switch()
state = ks.get_state()

print(f'Kill Switch Active: {state.is_active}')
if state.is_active:
    print('⚠️  WARNING: Kill switch is ACTIVE - trading is halted!')
else:
    print('✅ Kill switch ready')
" 2>/dev/null || echo "⚠️  Could not check kill switch"
else
    echo "⚠️  Railway CLI not installed"
fi
echo ""

echo "=================================="
echo "✅ Quick check complete!"
echo ""
echo "For full validation, run:"
echo "  railway run bash scripts/validate_phase1_production.sh"
echo ""
echo "For monitoring, run:"
echo "  railway run python3 scripts/monitor_phase1_production.py --once"
