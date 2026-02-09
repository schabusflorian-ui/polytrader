#!/bin/bash
# Watch Railway deployment and verify agents are generating signals
# Run: ./scripts/railway/watch_deployment.sh

echo "================================================================"
echo "  WATCHING RAILWAY DEPLOYMENT - AGENT VERIFICATION"
echo "================================================================"
echo ""
echo "Checking Railway logs for agent activity..."
echo "Looking for: signal generation, agent initialization, strategy execution"
echo ""
echo "Press Ctrl+C to stop"
echo ""

# Stream Railway logs and filter for agent activity
railway logs --service data-collection --tail 100 | grep -E "(agent_0|agent_15|SignalEngine|AutonomousAgent|PAPER|strategy_name)" --color=always
