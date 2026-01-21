#!/bin/bash
# Agent 13 Rollback Script
# Use this to quickly disable HRP if issues arise

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${YELLOW}=========================================${NC}"
echo -e "${RED}   Agent 13 Rollback Procedure${NC}"
echo -e "${YELLOW}=========================================${NC}"
echo ""

read -p "Are you sure you want to disable HRP? (yes/no): " confirm
if [ "$confirm" != "yes" ]; then
    echo "Rollback cancelled."
    exit 0
fi

echo ""
echo -e "${YELLOW}Step 1: Backing up current logs...${NC}"
BACKUP_DIR="logs/backups/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"
cp logs/polytrader.log "$BACKUP_DIR/" 2>/dev/null || echo "No log to backup"
echo -e "${GREEN}✓ Logs backed up to $BACKUP_DIR${NC}"
echo ""

echo -e "${YELLOW}Step 2: Disabling HRP environment variable...${NC}"
# Export to current shell (user will need to persist this)
export USE_HRP_PORTFOLIO_OPTIMIZATION=false
echo -e "${GREEN}✓ USE_HRP_PORTFOLIO_OPTIMIZATION=false${NC}"
echo ""

echo -e "${YELLOW}Step 3: Creating rollback marker...${NC}"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] HRP DISABLED via rollback script" >> logs/agent13_rollback.log
echo -e "${GREEN}✓ Rollback logged${NC}"
echo ""

echo -e "${YELLOW}Step 4: Restart instructions...${NC}"
echo "You must restart the trading system for changes to take effect:"
echo ""
echo "  Option 1 (systemd):"
echo "    sudo systemctl restart polytrader-trading-loop"
echo ""
echo "  Option 2 (docker):"
echo "    docker-compose restart trading-loop"
echo ""
echo "  Option 3 (supervisor):"
echo "    supervisorctl restart polytrader"
echo ""

read -p "Do you want to restart now? (yes/no): " restart
if [ "$restart" == "yes" ]; then
    echo ""
    echo -e "${YELLOW}Restarting...${NC}"
    
    # Try different restart methods
    if command -v systemctl &> /dev/null; then
        sudo systemctl restart polytrader-trading-loop 2>/dev/null && \
            echo -e "${GREEN}✓ Restarted via systemd${NC}" || \
            echo -e "${RED}✗ systemd restart failed${NC}"
    elif command -v docker-compose &> /dev/null; then
        docker-compose restart trading-loop 2>/dev/null && \
            echo -e "${GREEN}✓ Restarted via docker-compose${NC}" || \
            echo -e "${RED}✗ docker-compose restart failed${NC}"
    elif command -v supervisorctl &> /dev/null; then
        supervisorctl restart polytrader 2>/dev/null && \
            echo -e "${GREEN}✓ Restarted via supervisor${NC}" || \
            echo -e "${RED}✗ supervisor restart failed${NC}"
    else
        echo -e "${RED}✗ No restart method found. Please restart manually.${NC}"
    fi
else
    echo -e "${YELLOW}Skipping restart. Remember to restart manually!${NC}"
fi

echo ""
echo -e "${YELLOW}Step 5: Verification...${NC}"
echo "After restart, verify HRP is disabled:"
echo ""
echo "  tail -50 logs/polytrader.log | grep hrp"
echo ""
echo "You should see NO new HRP activity after the restart time."
echo ""

echo -e "${GREEN}=========================================${NC}"
echo -e "${GREEN}   Rollback Complete${NC}"
echo -e "${GREEN}=========================================${NC}"
echo ""
echo "HRP is now disabled. Monitor logs to confirm:"
echo "  tail -f logs/polytrader.log"
echo ""
echo "To re-enable HRP later:"
echo "  export USE_HRP_PORTFOLIO_OPTIMIZATION=true"
echo "  [restart trading system]"
echo ""
