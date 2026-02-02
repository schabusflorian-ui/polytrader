#!/bin/bash
# Quick script to check collection status

echo "╔══════════════════════════════════════════════════════════════════════╗"
echo "║                   COLLECTION STATUS CHECK                            ║"
echo "╚══════════════════════════════════════════════════════════════════════╝"
echo ""

# Check if collection is running
if pgrep -f "collect_trades_to_db.py" > /dev/null; then
    echo "✅ Collection Process: RUNNING"
    echo "   PID: $(pgrep -f 'collect_trades_to_db.py')"
else
    echo "❌ Collection Process: NOT RUNNING"
fi

echo ""
echo "📊 Latest Log Entries:"
echo "────────────────────────────────────────────────────────────────────────"
tail -20 continuous_collection.log 2>/dev/null | grep -v "websocket_invalid_json" | tail -10 || echo "No log file yet"

echo ""
echo "📈 Quick Data Check:"
echo "────────────────────────────────────────────────────────────────────────"
python3 analyze_collected_data_simple.py 2>/dev/null | grep -E "(Markets|Bars|Suitable)" || echo "Run: python3 analyze_collected_data_simple.py"

echo ""
echo "╚══════════════════════════════════════════════════════════════════════╝"
