#!/bin/bash
# Monitor Zero Edge Fix - Real-time monitoring script
# Usage: ./scripts/monitor_zero_edge_fix.sh

LOG_FILE="logs/trading_loop_zero_edge_fix.log"

if [ ! -f "$LOG_FILE" ]; then
    echo "❌ Log file not found: $LOG_FILE"
    echo "   Make sure trading loop is running"
    exit 1
fi

echo "=== Zero Edge Fix Monitoring ==="
echo "Log file: $LOG_FILE"
echo ""

# Check if process is running
if ! pgrep -f "trading_loop" > /dev/null; then
    echo "⚠️  WARNING: Trading loop process not found!"
    echo ""
fi

echo "📊 Adjustment Activity (Last 20 occurrences):"
echo "----------------------------------------"
tail -1000 "$LOG_FILE" 2>/dev/null | grep -E "historical_mean_applied|low_price_adjustment|high_price_adjustment|mean_reversion_adjustment|using_fallback_adjustment" | tail -20 || echo "No adjustments found yet"

echo ""
echo "📈 Edge Calculations (Last 15 with non-zero edge):"
echo "----------------------------------------"
tail -1000 "$LOG_FILE" 2>/dev/null | grep "edge_calculated" | grep -v "edge=0.0" | tail -15 | grep -oE "edge=[0-9.]+|edge_pct=[0-9.]+|is_value_bet=(True|False)|strategy=[a-z_]+" | head -30 || echo "No non-zero edges found yet"

echo ""
echo "⚠️  Zero Edge Warnings (Last 10):"
echo "----------------------------------------"
tail -1000 "$LOG_FILE" 2>/dev/null | grep "zero_edge_detected" | tail -10 || echo "No zero edge warnings (good!)"

echo ""
echo "✅ Signals Generated (Today):"
echo "----------------------------------------"
TODAY=$(date +%Y-%m-%d)
SIGNAL_COUNT=$(grep "signal_generated" "$LOG_FILE" 2>/dev/null | grep "$TODAY" | wc -l | tr -d ' ')
echo "Count: $SIGNAL_COUNT"
if [ "$SIGNAL_COUNT" -gt 0 ]; then
    echo "Last 5 signals:"
    grep "signal_generated" "$LOG_FILE" 2>/dev/null | grep "$TODAY" | tail -5
fi

echo ""
echo "🎯 Value Bets (Last 10):"
echo "----------------------------------------"
tail -1000 "$LOG_FILE" 2>/dev/null | grep "is_value_bet=True" | tail -10 || echo "No value bets found yet"

echo ""
echo "📝 Recent Activity (Last 10 lines):"
echo "----------------------------------------"
tail -10 "$LOG_FILE" 2>/dev/null

echo ""
echo "=== Monitoring Complete ==="
echo "Run this script periodically or use: watch -n 5 ./scripts/monitor_zero_edge_fix.sh"
