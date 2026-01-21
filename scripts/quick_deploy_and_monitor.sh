#!/bin/bash
#
# Agent 11: Quick Deploy and Monitor
#
# This script deploys Agent 11 and immediately starts monitoring.
#

set -e

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║                                                              ║"
echo "║       Agent 11: Deploy and Monitor                          ║"
echo "║                                                              ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# Check if deploy script exists
if [ ! -f "scripts/deploy_paper_trading.sh" ]; then
    echo "❌ Deploy script not found!"
    exit 1
fi

# Deploy
echo "🚀 Deploying Agent 11 in paper trading mode..."
echo ""
./scripts/deploy_paper_trading.sh

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Starting monitoring dashboard in 5 seconds..."
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
sleep 5

# Start monitoring
./scripts/monitor_agent11.sh
