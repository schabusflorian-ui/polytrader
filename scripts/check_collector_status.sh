#!/bin/bash
#
# Check if data collector is running and healthy
#

set -e

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo ""
echo "════════════════════════════════════════════════════════"
echo "  Data Collector Status Check"
echo "════════════════════════════════════════════════════════"
echo ""

# Check if process is running
COLLECTOR_PID=$(ps aux | grep "[c]ross_platform_data_collector" | awk '{print $2}' | head -1)

if [ -n "$COLLECTOR_PID" ]; then
    echo -e "${GREEN}✓${NC} Process running (PID: $COLLECTOR_PID)"
    
    # Check how long it's been running
    UPTIME=$(ps -p $COLLECTOR_PID -o etime= | xargs)
    echo "  Uptime: $UPTIME"
    
    # Check log file size
    if [ -f /tmp/data_collector.log ]; then
        LOG_SIZE=$(du -h /tmp/data_collector.log | cut -f1)
        echo "  Log size: $LOG_SIZE"
        
        # Check recent activity
        RECENT_LINES=$(tail -5 /tmp/data_collector.log)
        echo ""
        echo "Recent activity:"
        echo "$RECENT_LINES"
    fi
else
    echo -e "${RED}✗${NC} Process not running"
    echo ""
    echo "To start:"
    echo "  ./scripts/start_data_collection.sh 60"
fi

echo ""
echo "════════════════════════════════════════════════════════"

# Check database for collected data
if [ -n "$DATABASE_URL" ]; then
    echo ""
    echo "Database status:"
    psql "$DATABASE_URL" -t -c "
        SELECT 
            COUNT(*) as total_prices,
            COUNT(DISTINCT cross_platform_market_id) as markets,
            MAX(timestamp) as last_collection
        FROM cross_platform_prices;
    " 2>/dev/null || echo "  (database query failed)"
fi

echo ""
