#!/bin/bash
# Start Agent 01 with adjusted thresholds

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
echo "Starting Agent 01 with adjusted thresholds..."
echo ""
echo "Configuration:"
echo "  Min Liquidity: \$1,000 (was \$10,000)"
echo "  Min Edge: 5%"
echo "  Min Confidence: 70%"
echo "  Margin of Safety: 20%"
echo ""

# Start signal monitoring (will pass parameters via environment or code modification)
python3 scripts/monitor_signals_continuous.py \
  --interval 300 \
  --min-bars 30 \
  --log-file signal_monitor_adjusted.log \
  --signals-file signals_detected_adjusted.jsonl > monitor_adjusted_console.log 2>&1 &

MONITOR_PID=$!
echo "Signal monitor started (PID: $MONITOR_PID)"

sleep 2

# Start paper trading
python3 scripts/paper_trading_simulator.py \
  --capital 10000 \
  --interval 300 \
  --position-size 0.02 \
  --max-positions 10 \
  --min-bars 30 > paper_trading_adjusted.log 2>&1 &

TRADING_PID=$!
echo "Paper trading started (PID: $TRADING_PID)"

echo ""
echo "✅ Agent 01 deployed with adjusted thresholds!"
echo ""
echo "Monitor:"
echo "  tail -f signal_monitor_adjusted.log"
echo "  tail -f signals_detected_adjusted.jsonl"
echo ""
echo "To stop:"
echo "  kill $MONITOR_PID $TRADING_PID"
