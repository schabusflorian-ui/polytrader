#!/bin/bash

# Production Backfill Monitor
# Shows real-time progress, errors, and statistics

LOG_FILE=$(ls -t /Users/florianschabus/polytrader/logs/production_backfill_*.log 2>/dev/null | head -1)

if [ -z "$LOG_FILE" ]; then
    echo "❌ No production backfill log file found"
    exit 1
fi

echo "📊 Production Backfill Monitor"
echo "================================"
echo "Log file: $LOG_FILE"
echo ""

# Function to get latest stats
get_stats() {
    clear
    echo "📊 PRODUCTION BACKFILL - LIVE STATUS"
    echo "===================================="
    echo ""
    echo "⏰ Last Updated: $(date '+%Y-%m-%d %H:%M:%S')"
    echo ""
    
    # Get progress
    LATEST_MARKET=$(tail -1000 "$LOG_FILE" | grep -E "^\[[0-9]+/[0-9]+\]" | tail -1)
    if [ -n "$LATEST_MARKET" ]; then
        echo "🎯 Current Progress:"
        echo "   $LATEST_MARKET"
        echo ""
    fi
    
    # Calculate approximate completion percentage
    CURRENT=$(echo "$LATEST_MARKET" | grep -oE "\[([0-9]+)" | grep -oE "[0-9]+" | head -1)
    if [ -n "$CURRENT" ]; then
        PERCENT=$(awk "BEGIN {printf \"%.2f\", ($CURRENT/10000)*100}")
        echo "   Progress: $PERCENT% ($CURRENT/10,000 markets)"
        
        # Estimate time remaining (rough calculation)
        ELAPSED_SECONDS=$(($(date +%s) - $(stat -f %m "$LOG_FILE")))
        ELAPSED_MINUTES=$((ELAPSED_SECONDS / 60))
        if [ "$CURRENT" -gt 0 ]; then
            RATE=$(awk "BEGIN {printf \"%.2f\", $CURRENT/$ELAPSED_MINUTES}")
            REMAINING=$((10000 - CURRENT))
            ETA_MINUTES=$(awk "BEGIN {printf \"%.0f\", $REMAINING/$RATE}")
            ETA_HOURS=$(awk "BEGIN {printf \"%.1f\", $ETA_MINUTES/60}")
            echo "   Rate: $RATE markets/min"
            echo "   Estimated Time Remaining: ${ETA_HOURS}h (${ETA_MINUTES} minutes)"
        fi
        echo ""
    fi
    
    # Count successful operations
    OHLCV_BARS=$(tail -5000 "$LOG_FILE" | grep -c "bars_inserted" 2>/dev/null || echo "0")
    TRADERS=$(tail -5000 "$LOG_FILE" | grep -c "trader_profile" 2>/dev/null || echo "0")
    FACTORS=$(tail -5000 "$LOG_FILE" | grep -c "factor_scores" 2>/dev/null || echo "0")
    
    echo "📈 Data Collected (recent sample):"
    echo "   OHLCV Bars: $OHLCV_BARS inserts"
    echo "   Trader Profiles: $TRADERS profiles"
    echo "   Market Factors: $FACTORS calculations"
    echo ""
    
    # Show recent activity
    echo "🔄 Recent Activity:"
    tail -10 "$LOG_FILE" | grep -E "(INFO|WARNING)" | tail -5 | while read -r line; do
        # Extract key parts
        if echo "$line" | grep -q "WARNING"; then
            echo "   ⚠️  $(echo "$line" | grep -oE "WARNING.*" | cut -c1-70)"
        elif echo "$line" | grep -q "completed"; then
            echo "   ✅ $(echo "$line" | grep -oE "completed.*" | cut -c1-70)"
        elif echo "$line" | grep -q "started"; then
            echo "   ▶️  $(echo "$line" | grep -oE "started.*" | cut -c1-70)"
        fi
    done
    echo ""
    
    # Check for errors
    ERROR_COUNT=$(tail -1000 "$LOG_FILE" | grep -c "ERROR" 2>/dev/null || echo "0")
    if [ "$ERROR_COUNT" -gt 0 ]; then
        echo "⚠️  Errors Detected: $ERROR_COUNT in last 1000 lines"
        echo "   Last error:"
        tail -1000 "$LOG_FILE" | grep "ERROR" | tail -1 | cut -c1-100
        echo ""
    fi
    
    # System status
    echo "💻 System Status:"
    echo "   CPU: $(top -l 1 | grep "CPU usage" | awk '{print $3}' | sed 's/%//')"
    echo "   Memory: $(top -l 1 | grep "PhysMem" | awk '{print $2, $3, $4, $5, $6}')"
    echo ""
    
    echo "================================"
    echo "Press Ctrl+C to exit monitor"
    echo "Refreshing every 10 seconds..."
}

# Main loop
while true; do
    get_stats
    sleep 10
done
