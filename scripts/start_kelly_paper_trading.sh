#!/bin/bash
################################################################################
# Start Kelly Engine in Paper Trading Mode (Half Kelly)
#
# This script enables the Kelly engine with half Kelly (0.5 base fraction)
# and runs the trading system in paper trading mode.
################################################################################

set -e  # Exit on error

echo "================================================================================"
echo "KELLY ENGINE PAPER TRADING - HALF KELLY MODE"
echo "================================================================================"
echo ""

# Set Kelly configuration for paper trading
export USE_KELLY_BET_SIZING=true
export KELLY_BASE_FRACTION=0.5              # Half Kelly (50% of full Kelly)
export KELLY_MAX_BET_FRACTION=0.10          # Max 10% per bet
export KELLY_MAX_TOTAL_EXPOSURE=0.30        # Max 30% total exposure
export KELLY_MIN_EDGE_THRESHOLD=0.02        # Min 2% edge to bet
export KELLY_TRANSACTION_COST_RATE=0.02     # 2% transaction costs
export KELLY_MAX_LIQUIDITY_UTILIZATION=0.10 # Use max 10% of orderbook

# Paper trading configuration
export PAPER_TRADING=true
export LOG_LEVEL=INFO

echo "Kelly Configuration:"
echo "  - Base Fraction: $KELLY_BASE_FRACTION (Half Kelly)"
echo "  - Max Bet: $KELLY_MAX_BET_FRACTION (10%)"
echo "  - Max Total Exposure: $KELLY_MAX_TOTAL_EXPOSURE (30%)"
echo "  - Min Edge Threshold: $KELLY_MIN_EDGE_THRESHOLD (2%)"
echo "  - Transaction Costs: $KELLY_TRANSACTION_COST_RATE (2%)"
echo ""

# Check if database has markets
echo "Checking database for markets..."
MARKET_COUNT=$(psql polytrader -t -c "SELECT COUNT(*) FROM markets WHERE status='open'" 2>/dev/null || echo "0")
MARKET_COUNT=$(echo $MARKET_COUNT | xargs)  # Trim whitespace

echo "  - Open markets in database: $MARKET_COUNT"
echo ""

if [ "$MARKET_COUNT" -eq "0" ]; then
    echo "⚠️  WARNING: No open markets found in database"
    echo ""
    echo "To fetch markets, run:"
    echo "  python -m polytrader.data.ingestion.backfill --limit 100 --status open"
    echo ""
    echo "Continuing anyway (Kelly will initialize but won't generate signals)..."
    echo ""
fi

# Create log directory if it doesn't exist
mkdir -p logs

# Log file with timestamp
LOG_FILE="logs/kelly_paper_trading_$(date +%Y%m%d_%H%M%S).log"

echo "Starting Kelly Paper Trading..."
echo "  - Log file: $LOG_FILE"
echo "  - Mode: Paper Trading (Half Kelly)"
echo ""
echo "Press Ctrl+C to stop"
echo ""
echo "================================================================================"
echo ""

# Start the trading system
python3 -m polytrader.orchestration.trading_loop 2>&1 | tee "$LOG_FILE"
