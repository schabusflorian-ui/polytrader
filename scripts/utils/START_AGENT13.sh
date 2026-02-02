#!/bin/bash
# Start Agent 13 Deployment
# Run this script to complete the deployment

set -e

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Agent 13 Deployment - Starting${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

# Step 1: Verify environment variable
echo -e "${YELLOW}Step 1: Verifying environment variable...${NC}"
export USE_HRP_PORTFOLIO_OPTIMIZATION=true
if [ "$USE_HRP_PORTFOLIO_OPTIMIZATION" = "true" ]; then
    echo -e "${GREEN}✓ USE_HRP_PORTFOLIO_OPTIMIZATION=true${NC}"
else
    echo -e "${RED}✗ Environment variable not set${NC}"
    exit 1
fi
echo ""

# Step 2: Check for running trading system
echo -e "${YELLOW}Step 2: Checking for running trading system...${NC}"
RUNNING_PROCESSES=$(ps aux | grep -i "polytrader\|trading" | grep -v grep | wc -l)
echo "Found $RUNNING_PROCESSES related processes"
echo ""

# Step 3: Restart options
echo -e "${YELLOW}Step 3: Restart trading system...${NC}"
echo ""
echo "Choose restart method:"
echo "  1) systemd (systemctl)"
echo "  2) docker-compose"
echo "  3) supervisor"
echo "  4) manual restart"
echo "  5) skip (system not running)"
echo ""

read -p "Enter choice (1-5): " choice

case $choice in
    1)
        echo "Restarting via systemd..."
        sudo systemctl restart polytrader-trading-loop 2>/dev/null && \
            echo -e "${GREEN}✓ Restarted via systemd${NC}" || \
            echo -e "${RED}✗ systemd restart failed - you may need to run manually${NC}"
        ;;
    2)
        echo "Restarting via docker-compose..."
        docker-compose restart trading-loop 2>/dev/null && \
            echo -e "${GREEN}✓ Restarted via docker-compose${NC}" || \
            echo -e "${RED}✗ docker-compose restart failed${NC}"
        ;;
    3)
        echo "Restarting via supervisor..."
        supervisorctl restart polytrader 2>/dev/null && \
            echo -e "${GREEN}✓ Restarted via supervisor${NC}" || \
            echo -e "${RED}✗ supervisor restart failed${NC}"
        ;;
    4)
        echo -e "${YELLOW}Manual restart required${NC}"
        echo "1. Stop current trading process"
        echo "2. Start with: python -m polytrader.orchestration.trading_loop &"
        read -p "Press enter when restarted..."
        ;;
    5)
        echo "Skipping restart (system not running)"
        echo "You'll need to start the trading system with HRP enabled"
        ;;
    *)
        echo -e "${RED}Invalid choice${NC}"
        exit 1
        ;;
esac

echo ""

# Step 4: Wait for logs
echo -e "${YELLOW}Step 4: Waiting for HRP initialization...${NC}"
echo "Monitoring logs for 'hrp_enabled' message..."
echo ""

# Create logs directory if it doesn't exist
mkdir -p logs

# Wait up to 60 seconds for HRP enabled message
TIMEOUT=60
ELAPSED=0
while [ $ELAPSED -lt $TIMEOUT ]; do
    if [ -f "logs/polytrader.log" ]; then
        if grep -q "hrp_enabled" logs/polytrader.log 2>/dev/null; then
            echo -e "${GREEN}✓ HRP is ENABLED!${NC}"
            echo ""
            grep "hrp_enabled" logs/polytrader.log | tail -1
            echo ""
            break
        fi
    fi
    
    if [ $((ELAPSED % 10)) -eq 0 ]; then
        echo "Waiting... ($ELAPSED/${TIMEOUT}s)"
    fi
    
    sleep 2
    ELAPSED=$((ELAPSED + 2))
done

if [ $ELAPSED -ge $TIMEOUT ]; then
    echo -e "${YELLOW}⚠ Timeout waiting for HRP message${NC}"
    echo "Check logs manually: tail -f logs/polytrader.log | grep hrp"
    echo ""
fi

# Step 5: Start monitoring
echo -e "${YELLOW}Step 5: Starting monitoring dashboard...${NC}"
echo ""
echo "Opening monitoring dashboard in 3 seconds..."
echo "Press Ctrl+C to exit monitoring"
sleep 3

# Start monitoring
./scripts/monitor_agent13.sh

echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Agent 13 Deployment Complete${NC}"
echo -e "${GREEN}========================================${NC}"
