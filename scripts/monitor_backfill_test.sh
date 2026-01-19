#!/bin/bash

# Monitor the stratified backfill test
LOG_FILE=$(ls -t /Users/florianschabus/polytrader/logs/test_backfill_*.log 2>/dev/null | head -1)

echo "==================================="
echo "Stratified Backfill Test Monitor"
echo "==================================="
echo ""

if [ -z "$LOG_FILE" ]; then
    echo "❌ No log file found"
    exit 1
fi

echo "📄 Log file: $LOG_FILE"
echo ""

# Check if process is still running
if pgrep -f "unified_backfill.py --stratified" > /dev/null 2>&1; then
    echo "🔄 Status: RUNNING"
else
    echo "✅ Status: COMPLETED"
fi

echo ""
echo "📊 Progress Metrics:"
echo "-------------------"

# Count lines in log
LINES=$(wc -l < "$LOG_FILE")
echo "Log lines: $LINES"

# Count completed markets
COMPLETED_MARKETS=$(grep -c "backfill_market_all_outcomes_completed" "$LOG_FILE" 2>/dev/null || echo "0")
echo "Completed markets: $COMPLETED_MARKETS / 100"

# Count API calls
API_CALLS=$(grep -c "api_call" "$LOG_FILE" 2>/dev/null || echo "0")
echo "API calls made: $API_CALLS"

# Check for trader data collection
TRADER_LOGS=$(grep -c "trader" "$LOG_FILE" 2>/dev/null || echo "0")
echo "Trader references: $TRADER_LOGS"

# Check for factor calculations
FACTOR_LOGS=$(grep -c "factor" "$LOG_FILE" 2>/dev/null || echo "0")
echo "Factor references: $FACTOR_LOGS"

echo ""
echo "🔍 Latest Activity:"
echo "-------------------"
tail -5 "$LOG_FILE" | grep -oE "market_id=[0-9]+" | tail -1

echo ""
echo "⏱️  Last Update: $(stat -f "%Sm" -t "%Y-%m-%d %H:%M:%S" "$LOG_FILE")"

# Check for errors
ERRORS=$(grep -iE "(ERROR|Exception|Traceback)" "$LOG_FILE" 2>/dev/null | wc -l)
if [ "$ERRORS" -gt 0 ]; then
    echo ""
    echo "⚠️  Errors found: $ERRORS"
    echo "Last error:"
    grep -iE "(ERROR|Exception)" "$LOG_FILE" | tail -1
fi

echo ""
