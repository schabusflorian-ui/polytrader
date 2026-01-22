#!/bin/bash
# Monitor Agent 10 (Edge Estimation) activity in real-time

echo "=========================================="
echo "AGENT 10 LIVE MONITORING"
echo "=========================================="
echo ""
echo "Monitoring edge estimation activity..."
echo "Press Ctrl+C to stop"
echo ""

# Color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

LOG_FILE="${LOG_FILE:-logs/polytrader.log}"

if [ ! -f "$LOG_FILE" ]; then
    echo "⚠️  Log file not found: $LOG_FILE"
    echo "   Creating empty file..."
    mkdir -p logs
    touch "$LOG_FILE"
fi

echo "Monitoring: $LOG_FILE"
echo ""

# Monitor edge estimates
echo "${GREEN}=== Edge Estimates ===${NC}"
tail -f "$LOG_FILE" | grep --line-buffered "enhanced_edge_estimate" | while read line; do
    echo "[$(date +%H:%M:%S)] $line"
done &

# Monitor Kelly adjustments
echo "${YELLOW}=== Kelly Adjustments ===${NC}"
tail -f "$LOG_FILE" | grep --line-buffered "kelly_reduced_for_edge_uncertainty" | while read line; do
    echo "[$(date +%H:%M:%S)] $line"
done &

# Monitor outcome recording
echo "${GREEN}=== Outcome Recording ===${NC}"
tail -f "$LOG_FILE" | grep --line-buffered "edge_outcome_recorded" | while read line; do
    echo "[$(date +%H:%M:%S)] $line"
done &

# Monitor volatility calculations
echo "${YELLOW}=== Volatility Calculations ===${NC}"
tail -f "$LOG_FILE" | grep --line-buffered -E "volatility.*calculated|calculate_volatility" | while read line; do
    echo "[$(date +%H:%M:%S)] $line"
done &

# Monitor bot activity
echo "${GREEN}=== Bot Activity Detection ===${NC}"
tail -f "$LOG_FILE" | grep --line-buffered "bot_activity" | while read line; do
    echo "[$(date +%H:%M:%S)] $line"
done &

# Wait for interrupt
trap 'kill $(jobs -p); exit' INT TERM
wait
