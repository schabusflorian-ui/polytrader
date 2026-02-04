#!/bin/bash
# Deploy Agent 01 with Adjusted Thresholds (Version 2)
# Based on diagnostic findings: lowered min liquidity from $10k to $1k

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
echo "================================================================================"
echo "AGENT 01 - VALUE HUNTER (Adjusted Thresholds)"
echo "================================================================================"
echo ""
echo "📊 Configuration:"
echo "   Min Liquidity: \$1,000 (changed from \$10,000)"
echo "   Min Edge: 5%"
echo "   Min Confidence: 70%"
echo "   Margin of Safety: 20%"
echo "   Scan Interval: 5 minutes"
echo ""
echo "🔍 Diagnostic Results:"
echo "   - Markets passing with \$10k threshold: 0 (0%)"
echo "   - Markets passing with \$1k threshold: ~3,775 (79%)"
echo "   - Found 3 markets that passed 3/4 checks (failed only on liquidity)"
echo ""
echo "================================================================================"
echo ""

# Stop any existing processes
pkill -f "monitor_signals_continuous.py" 2>/dev/null
pkill -f "paper_trading_simulator.py" 2>/dev/null
sleep 2

# Start signal monitoring with adjusted thresholds
echo "Starting signal monitor..."
python3 scripts/monitor_signals_continuous.py \
  --interval 300 \
  --min-bars 30 \
  --min-liquidity 1000 \
  --min-edge 0.05 \
  --min-confidence 0.70 \
  --log-file signal_monitor.log \
  --signals-file signals_detected.jsonl > /dev/null 2>&1 &

MONITOR_PID=$!
echo "  ✓ Signal Monitor (PID: $MONITOR_PID)"

sleep 2

# Start paper trading
echo "Starting paper trading..."
python3 scripts/paper_trading_simulator.py \
  --capital 10000 \
  --interval 300 \
  --position-size 0.02 \
  --max-positions 10 \
  --min-bars 30 > /dev/null 2>&1 &

TRADING_PID=$!
echo "  ✓ Paper Trading (PID: $TRADING_PID)"

sleep 2

# Verify processes are running
if ps -p $MONITOR_PID > /dev/null && ps -p $TRADING_PID > /dev/null; then
    echo ""
    echo "================================================================================"
    echo "✅ DEPLOYMENT SUCCESSFUL"
    echo "================================================================================"
    echo ""
    echo "Processes:"
    echo "  Signal Monitor: PID $MONITOR_PID"
    echo "  Paper Trading:  PID $TRADING_PID"
    echo ""
    echo "Logs:"
    echo "  tail -f signal_monitor.log | grep -v sqlalchemy"
    echo "  tail -f signals_detected.jsonl"
    echo ""
    echo "Monitor dashboard:"
    echo "  python3 scripts/watch_deployment.py"
    echo ""
    echo "Expected: Signals should appear within 5-30 minutes!"
    echo ""
    echo "To stop:"
    echo "  pkill -f monitor_signals_continuous"
    echo "  pkill -f paper_trading_simulator"
    echo ""
    echo "================================================================================"
    
    # Save PIDs
    echo "$MONITOR_PID" > .agent01_monitor.pid
    echo "$TRADING_PID" > .agent01_trading.pid
else
    echo ""
    echo "❌ DEPLOYMENT FAILED - Check logs for errors"
    echo ""
    exit 1
fi
