#!/bin/bash
# Start live trading with Agent 10 (Edge Estimation) enabled

echo "=========================================="
echo "STARTING LIVE TRADING WITH AGENT 10"
echo "=========================================="
echo ""

# Set environment variables
export USE_KELLY_BET_SIZING=true
export USE_ENHANCED_EDGE_ESTIMATION=true
export EDGE_USE_CONSERVATIVE=true
export LOG_LEVEL=INFO

echo "Environment configured:"
echo "  USE_KELLY_BET_SIZING=$USE_KELLY_BET_SIZING"
echo "  USE_ENHANCED_EDGE_ESTIMATION=$USE_ENHANCED_EDGE_ESTIMATION"
echo "  EDGE_USE_CONSERVATIVE=$EDGE_USE_CONSERVATIVE"
echo ""

# Check database connection
echo "Checking database connection..."
python3 -c "
from polytrader.data.storage import get_database
db = get_database()
with db.session() as session:
    from sqlalchemy import text
    result = session.execute(text('SELECT 1')).scalar()
    print('✅ Database connected')
" 2>&1

if [ $? -ne 0 ]; then
    echo "❌ Database connection failed"
    exit 1
fi

# Check OHLCV data
echo ""
echo "Checking data availability..."
python3 -c "
from polytrader.data.storage import get_database
db = get_database()
with db.session() as session:
    from sqlalchemy import text
    count = session.execute(text('SELECT COUNT(*) FROM ohlcv_bars')).scalar()
    print(f'✅ OHLCV bars: {count:,}')
" 2>&1

# Create logs directory
mkdir -p logs

echo ""
echo "Starting trading system..."
echo "Monitor logs: tail -f logs/polytrader.log | grep -E 'edge|kelly|outcome'"
echo "Or use: ./scripts/monitor_agent10_live.sh"
echo ""
echo "Press Ctrl+C to stop"
echo ""

# Start trader
python3 scripts/run_trader.py
