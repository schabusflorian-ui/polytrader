#!/bin/bash
# Live monitoring for Agents 10 & 12
# Run this to watch agents in action

echo "========================================="
echo "🎯 Agent 10 & 12 Live Monitor"
echo "========================================="
echo "Trading Loop PID: $(ps aux | grep 'trading_loop' | grep -v grep | awk '{print $2}')"
echo "Started: $(date)"
echo ""

# Color codes
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${GREEN}✅ Agent Infrastructure Initialized${NC}"
grep "agent_infrastructure_initialized" logs/trading_loop_agent_integration.log | tail -1

echo ""
echo -e "${BLUE}📊 Current Database Status:${NC}"
psql -d polytrader -t -c "SELECT 'Outcomes: ' || COUNT(*) FROM trade_outcomes;" 2>/dev/null || echo "❌ DB connection failed"
psql -d polytrader -t -c "SELECT 'IC Metrics: ' || COUNT(*) FROM strategy_ic_metrics;" 2>/dev/null || echo "No IC metrics yet"

echo ""
echo "========================================="
echo -e "${YELLOW}🔴 LIVE MONITORING (Ctrl+C to stop)${NC}"
echo "========================================="
echo ""

# Monitor in real-time with color coding
tail -f logs/trading_loop_agent_integration.log | grep --line-buffered -E \
  "enhanced_edge_estimate|volatility_calculated|bot_activity_detected|kelly_reduced_for_edge_uncertainty|outcome_recorded_for_agents|ic_computation|strategy_filtered_by_ic|low_ic_detected|agent_infrastructure" | \
  sed -E \
    -e "s/(enhanced_edge_estimate)/$(printf "${GREEN}")\1$(printf "${NC}")/g" \
    -e "s/(volatility_calculated|bot_activity_detected)/$(printf "${BLUE}")\1$(printf "${NC}")/g" \
    -e "s/(kelly_reduced_for_edge_uncertainty)/$(printf "${YELLOW}")\1$(printf "${NC}")/g" \
    -e "s/(outcome_recorded_for_agents)/$(printf "${GREEN}")\1$(printf "${NC}")/g" \
    -e "s/(low_ic_detected)/$(printf "${RED}")\1$(printf "${NC}")/g"
