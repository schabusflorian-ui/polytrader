#!/bin/bash
# Agent 01 (Value Hunter) Deployment Script
# Quick deployment for signal monitoring and paper trading

set -e

echo "======================================================================="
echo "AGENT 01 (VALUE HUNTER) - DEPLOYMENT"
echo "======================================================================="
echo ""

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Check if Python is available
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}✗ Python 3 not found${NC}"
    exit 1
fi

echo -e "${GREEN}✓${NC} Python 3 found"

# Step 1: Check data readiness
echo ""
echo "Step 1: Checking data readiness..."
echo "-----------------------------------------------------------------------"

if python3 scripts/check_data_readiness.py --min-bars 30 --min-markets 5; then
    echo -e "${GREEN}✓ Data ready for deployment${NC}"
else
    echo -e "${YELLOW}⚠ Data not fully ready, but proceeding anyway${NC}"
    echo "  (Monitoring will start once sufficient data is available)"
fi

# Step 2: Start signal monitoring
echo ""
echo "Step 2: Starting signal monitoring..."
echo "-----------------------------------------------------------------------"

# Check if already running
if pgrep -f "monitor_signals_continuous.py" > /dev/null; then
    echo -e "${YELLOW}⚠ Signal monitoring already running${NC}"
    echo "  To restart, first stop it with: pkill -f monitor_signals_continuous"
else
    nohup python3 scripts/monitor_signals_continuous.py \
        --interval 300 \
        --min-bars 30 \
        > signal_monitor.log 2>&1 &
    
    MONITOR_PID=$!
    echo $MONITOR_PID > signal_monitor.pid
    echo -e "${GREEN}✓ Signal monitoring started (PID: $MONITOR_PID)${NC}"
    echo "  Log: signal_monitor.log"
    echo "  Signals: signals_detected.jsonl"
fi

# Step 3: Start paper trading
echo ""
echo "Step 3: Starting paper trading..."
echo "-----------------------------------------------------------------------"

# Check if already running
if pgrep -f "paper_trading_simulator.py" > /dev/null; then
    echo -e "${YELLOW}⚠ Paper trading already running${NC}"
    echo "  To restart, first stop it with: pkill -f paper_trading_simulator"
else
    nohup python3 scripts/paper_trading_simulator.py \
        --capital 10000 \
        --interval 300 \
        --position-size 0.02 \
        --max-positions 10 \
        --min-bars 30 \
        > paper_trading.log 2>&1 &
    
    TRADING_PID=$!
    echo $TRADING_PID > paper_trading.pid
    echo -e "${GREEN}✓ Paper trading started (PID: $TRADING_PID)${NC}"
    echo "  Log: paper_trading.log"
    echo "  Trades: paper_trades.jsonl"
fi

# Summary
echo ""
echo "======================================================================="
echo "DEPLOYMENT COMPLETE"
echo "======================================================================="
echo ""
echo "Services running:"
echo "  • Signal Monitoring: Check 'signal_monitor.log'"
echo "  • Paper Trading: Check 'paper_trading.log'"
echo ""
echo "Monitor progress:"
echo "  tail -f signal_monitor.log"
echo "  tail -f paper_trading.log"
echo ""
echo "Check signals generated:"
echo "  wc -l signals_detected.jsonl"
echo "  tail signals_detected.jsonl"
echo ""
echo "Check trades executed:"
echo "  wc -l paper_trades.jsonl"
echo "  tail paper_trades.jsonl"
echo ""
echo "Analyze learnings (after 24h):"
echo "  python3 scripts/analyze_learnings.py"
echo ""
echo "Stop services:"
echo "  pkill -f monitor_signals_continuous"
echo "  pkill -f paper_trading_simulator"
echo ""
echo "======================================================================="
echo ""
