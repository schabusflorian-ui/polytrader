#!/bin/bash
#
# Agent 11: Paper Trading Deployment Script
#
# This script safely deploys Agent 11 features in paper trading mode.
# Run this script to enable correlation-aware position sizing for testing.
#

set -e  # Exit on error

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║                                                              ║"
echo "║       Agent 11: Paper Trading Deployment                    ║"
echo "║                                                              ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if running as root (needed for systemctl)
if [ "$EUID" -eq 0 ]; then
  echo -e "${YELLOW}⚠️  Running as root. This is OK for systemctl commands.${NC}"
fi

# Confirmation
echo -e "${YELLOW}This will deploy Agent 11 in PAPER TRADING mode.${NC}"
echo "Features to be enabled:"
echo "  • Correlation-aware position sizing"
echo "  • Systemic risk detection"
echo "  • Portfolio variance constraints"
echo "  • Correlation arbitrage detection"
echo ""
read -p "Continue? (yes/no): " confirm

if [ "$confirm" != "yes" ]; then
  echo "Deployment cancelled."
  exit 0
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 1: Setting Environment Variables"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Set environment variables
export TRADING_MODE=paper
export USE_CORRELATION_FEATURES=true

# Conservative settings for paper trading
export MAX_PORTFOLIO_VARIANCE=0.05
export HIGH_CORRELATION_THRESHOLD=0.6
export MAX_CORRELATED_POSITIONS=2
export LOG_LEVEL=INFO

echo "✅ Environment configured for paper trading"
echo "   TRADING_MODE=$TRADING_MODE"
echo "   USE_CORRELATION_FEATURES=$USE_CORRELATION_FEATURES"
echo "   MAX_PORTFOLIO_VARIANCE=$MAX_PORTFOLIO_VARIANCE"

# Save to environment file if it exists
if [ -f /etc/polytrader/env ]; then
  echo ""
  echo "Updating /etc/polytrader/env..."
  
  # Backup
  cp /etc/polytrader/env /etc/polytrader/env.backup.$(date +%Y%m%d_%H%M%S)
  
  # Update or add variables
  grep -q "TRADING_MODE=" /etc/polytrader/env && \
    sed -i 's/^TRADING_MODE=.*/TRADING_MODE=paper/' /etc/polytrader/env || \
    echo "TRADING_MODE=paper" >> /etc/polytrader/env
  
  grep -q "USE_CORRELATION_FEATURES=" /etc/polytrader/env && \
    sed -i 's/^USE_CORRELATION_FEATURES=.*/USE_CORRELATION_FEATURES=true/' /etc/polytrader/env || \
    echo "USE_CORRELATION_FEATURES=true" >> /etc/polytrader/env
  
  echo "✅ Environment file updated"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 2: Pulling Latest Code"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
# Check if on correct branch
current_branch=$(git branch --show-current)
if [ "$current_branch" != "main" ]; then
  echo -e "${YELLOW}⚠️  Currently on branch: $current_branch${NC}"
  read -p "Checkout main branch? (yes/no): " checkout
  if [ "$checkout" == "yes" ]; then
    git checkout main
  fi
fi

git pull origin main
echo "✅ Code updated to latest"

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 3: Restarting Services"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Check if systemctl is available
if command -v systemctl &> /dev/null; then
  echo "Restarting polytrader services..."
  
  # Restart API
  if systemctl list-units --full -all | grep -q polytrader-api; then
    systemctl restart polytrader-api
    echo "✅ polytrader-api restarted"
  else
    echo -e "${YELLOW}⚠️  polytrader-api service not found${NC}"
  fi
  
  # Restart trading loop
  if systemctl list-units --full -all | grep -q polytrader-trading-loop; then
    systemctl restart polytrader-trading-loop
    echo "✅ polytrader-trading-loop restarted"
  else
    echo -e "${YELLOW}⚠️  polytrader-trading-loop service not found${NC}"
  fi
  
elif command -v docker-compose &> /dev/null; then
  echo "Using docker-compose..."
  docker-compose restart api trading-loop
  echo "✅ Services restarted via docker-compose"
  
else
  echo -e "${RED}❌ No service manager found (systemctl or docker-compose)${NC}"
  echo "   Please restart services manually"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 4: Verification"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Wait for services to start
echo "Waiting for services to start (10 seconds)..."
sleep 10

# Check API health
echo ""
echo "Checking API health..."
if curl -s http://localhost:8000/health > /dev/null; then
  health=$(curl -s http://localhost:8000/health)
  echo "✅ API is responding"
  
  # Check trading mode
  if echo "$health" | grep -q '"trading_mode".*"paper"'; then
    echo -e "${GREEN}✅ Paper trading mode confirmed${NC}"
  else
    echo -e "${RED}❌ Trading mode not set to paper!${NC}"
  fi
else
  echo -e "${RED}❌ API not responding${NC}"
  echo "   Check logs: tail -f /var/log/polytrader.log"
fi

# Check correlation features
echo ""
echo "Checking correlation features..."
if curl -s http://localhost:8000/api/risk/correlations > /dev/null; then
  echo "✅ Correlation API responding"
else
  echo -e "${YELLOW}⚠️  Correlation API not responding yet${NC}"
  echo "   This is normal, may take a minute to initialize"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo -e "${GREEN}✅ Paper Trading Deployment Complete!${NC}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📊 Monitoring Commands:"
echo ""
echo "  # Watch for correlation monitor startup:"
echo "  tail -f /var/log/polytrader.log | grep correlation_monitor_started"
echo ""
echo "  # Monitor position reductions:"
echo "  tail -f /var/log/polytrader.log | grep position_size_reduced"
echo ""
echo "  # Check portfolio variance:"
echo "  curl http://localhost:8000/api/risk/correlations | jq .portfolio_variance"
echo ""
echo "  # Full monitoring suite:"
echo "  ./MONITORING_QUERIES.sh"
echo ""
echo "📚 Documentation:"
echo "  • PAPER_TRADING_DEPLOYMENT.md - Complete guide"
echo "  • PRODUCTION_MONITORING_GUIDE.md - Monitoring instructions"
echo ""
echo "⏱️  Recommendation: Monitor for 7+ days before production"
echo ""
echo "🎉 Happy paper trading!"
echo ""
