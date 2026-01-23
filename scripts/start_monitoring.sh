#!/bin/bash
# Start monitoring loop in background

cd "$(dirname "$0")/.."

# Create logs directory if it doesn't exist
mkdir -p logs

# Start monitoring script
echo "Starting signal generation monitoring..."
echo "Monitoring will run for 12 hours"
echo "Logs will be saved to logs/signal_monitoring_*.json"
echo ""
echo "To view live logs: tail -f logs/trading_loop.log"
echo "To stop: pkill -f monitor_signal_generation_12h"
echo ""

nohup python3 scripts/monitor_signal_generation_12h.py > logs/monitoring.log 2>&1 &
MONITOR_PID=$!

echo "Monitoring started (PID: $MONITOR_PID)"
echo "Check logs/monitoring.log for output"
echo ""
echo "To check status: ps aux | grep monitor_signal_generation_12h"
