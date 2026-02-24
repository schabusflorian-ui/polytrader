#!/bin/bash
# Run Phase 1 Production Validation NOW
# Execute these commands in sequence

echo "🚀 Phase 1 Production Validation"
echo "================================="
echo ""

# Step 1: Apply Migration 085
echo "📊 Step 1: Applying Migration 085..."
echo "-----------------------------------"
railway run python3 -c "
from sqlalchemy import create_engine, text
import os

engine = create_engine(os.getenv('DATABASE_URL'))

sql = '''
ALTER TABLE kill_switch_state
ADD COLUMN IF NOT EXISTS signal_generation_stopped BOOLEAN DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS pending_orders_cancelled BOOLEAN DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS positions_closed BOOLEAN DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS should_close_positions BOOLEAN DEFAULT FALSE;
'''

with engine.connect() as conn:
    conn.execute(text(sql))
    conn.commit()

print('✅ Migration 085 applied successfully')
"

echo ""
echo "✅ Step 1 Complete"
echo ""

# Step 2: Run Full Validation
echo "🔍 Step 2: Running Full Validation..."
echo "--------------------------------------"
railway run -e ENVIRONMENT=production bash scripts/validate_phase1_production.sh

echo ""
echo "✅ Step 2 Complete"
echo ""

# Step 3: Quick Health Check
echo "💚 Step 3: Quick Health Check..."
echo "---------------------------------"
railway run python3 scripts/monitor_phase1_production.py --once

echo ""
echo "✅ Step 3 Complete"
echo ""

echo "================================="
echo "✅ ALL VALIDATION COMPLETE!"
echo ""
echo "If all checks passed, Phase 1 is deployed successfully!"
echo ""
echo "Next: Monitor for 24 hours with:"
echo "  railway run python3 scripts/monitor_phase1_production.py --interval 60"
