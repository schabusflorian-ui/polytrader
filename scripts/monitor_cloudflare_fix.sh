#!/bin/bash
# Monitor market discovery logs to validate Cloudflare User-Agent fix

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1

echo "====================================================================="
echo "Cloudflare User-Agent Fix - Validation Monitor"
echo "====================================================================="
echo ""

# Baseline: Previous run BEFORE fix (14:00 run)
BASELINE_LOG="logs/market_discovery_20260221_140000.log"
BASELINE_ERRORS=$(grep -ci "cloudflare\|You have been blocked" "$BASELINE_LOG" 2>/dev/null || echo "0")

echo "BASELINE (before fix):"
echo "  Log: $BASELINE_LOG"
echo "  Cloudflare errors: $BASELINE_ERRORS"
echo ""

# Wait for next market discovery run (runs at minute 0 of each hour)
CURRENT_MINUTE=$(date +%M)
CURRENT_HOUR=$(date +%H)

if [ "$CURRENT_MINUTE" -lt "55" ]; then
    NEXT_HOUR=$CURRENT_HOUR
else
    NEXT_HOUR=$(( (CURRENT_HOUR + 1) % 24 ))
fi

echo "Next scheduled market discovery run: ${NEXT_HOUR}:00"
echo "Current time: $(date '+%H:%M')"
echo ""

# Calculate minutes until next run
MINUTES_UNTIL_RUN=$(( (60 - CURRENT_MINUTE) % 60 ))
if [ "$MINUTES_UNTIL_RUN" -eq 0 ]; then
    MINUTES_UNTIL_RUN=60
fi

echo "Waiting for next run (approximately $MINUTES_UNTIL_RUN minutes)..."
echo "Press Ctrl+C to stop monitoring"
echo ""

# Wait for next run to start (plus 2 minutes buffer)
WAIT_SECONDS=$(( (MINUTES_UNTIL_RUN + 2) * 60 ))
sleep $WAIT_SECONDS

# Find most recent log file
LATEST_LOG=$(ls -t logs/market_discovery_*.log 2>/dev/null | head -1)

if [ -z "$LATEST_LOG" ]; then
    echo "ERROR: No market discovery logs found"
    exit 1
fi

echo "Checking latest log: $LATEST_LOG"

# Wait for log to finish (check if it's still being written)
echo "Waiting for market discovery to complete..."
PREV_SIZE=0
STABLE_COUNT=0

while true; do
    sleep 30
    CURRENT_SIZE=$(wc -c < "$LATEST_LOG" 2>/dev/null || echo "0")

    if [ "$CURRENT_SIZE" -eq "$PREV_SIZE" ]; then
        STABLE_COUNT=$(( STABLE_COUNT + 1 ))
        if [ "$STABLE_COUNT" -ge 3 ]; then
            echo "Log file stable - discovery complete"
            break
        fi
    else
        STABLE_COUNT=0
    fi

    PREV_SIZE=$CURRENT_SIZE
    echo "  Log size: $(numfmt --to=iec $CURRENT_SIZE) (still growing...)"
done

echo ""
echo "====================================================================="
echo "RESULTS"
echo "====================================================================="

# Count errors in new log
NEW_ERRORS=$(grep -ci "cloudflare\|You have been blocked" "$LATEST_LOG" 2>/dev/null || echo "0")

echo ""
echo "AFTER FIX:"
echo "  Log: $LATEST_LOG"
echo "  Cloudflare errors: $NEW_ERRORS"
echo ""

# Calculate improvement
if [ "$BASELINE_ERRORS" -gt 0 ]; then
    REDUCTION=$(( BASELINE_ERRORS - NEW_ERRORS ))
    REDUCTION_PCT=$(( (REDUCTION * 100) / BASELINE_ERRORS ))

    echo "IMPROVEMENT:"
    echo "  Errors reduced by: $REDUCTION (${REDUCTION_PCT}%)"
    echo ""

    if [ "$REDUCTION_PCT" -ge 90 ]; then
        echo "✓ SUCCESS: Cloudflare blocking reduced by ${REDUCTION_PCT}%"
        echo "  User-Agent fix is working correctly!"
    elif [ "$REDUCTION_PCT" -ge 50 ]; then
        echo "⚠ PARTIAL SUCCESS: Cloudflare blocking reduced by ${REDUCTION_PCT}%"
        echo "  Fix is helping but may need further optimization"
    else
        echo "✗ ISSUE: Cloudflare blocking only reduced by ${REDUCTION_PCT}%"
        echo "  Fix may not be working as expected"
    fi
else
    echo "No baseline errors to compare"
fi

echo ""
echo "====================================================================="
