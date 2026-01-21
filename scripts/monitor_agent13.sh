#!/bin/bash
# Agent 13 Real-Time Monitoring Dashboard
# Run this in a terminal to monitor HRP activity

echo "=========================================="
echo "  Agent 13: HRP Portfolio Optimization"
echo "  Real-Time Monitoring Dashboard"
echo "=========================================="
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

while true; do
    clear
    echo -e "${GREEN}=== Agent 13 Status ===${NC}"
    echo "Last updated: $(date)"
    echo ""
    
    # Check if HRP is enabled
    echo -e "${YELLOW}[1] HRP Status:${NC}"
    if grep -q "hrp_enabled" logs/polytrader.log 2>/dev/null; then
        echo -e "  ${GREEN}✓ HRP is ENABLED${NC}"
        grep "hrp_enabled" logs/polytrader.log | tail -1
    else
        echo -e "  ${RED}✗ HRP not detected in logs${NC}"
    fi
    echo ""
    
    # HRP Activity (last 10 events)
    echo -e "${YELLOW}[2] Recent HRP Activity (last 5):${NC}"
    grep "hrp_reweighting" logs/polytrader.log 2>/dev/null | tail -5 | while read line; do
        echo "  • $line"
    done
    echo ""
    
    # Rebalancing Events
    echo -e "${YELLOW}[3] Rebalancing Events (today):${NC}"
    REBALANCE_COUNT=$(grep "rebalance" logs/polytrader.log 2>/dev/null | grep "$(date +%Y-%m-%d)" | wc -l | tr -d ' ')
    if [ "$REBALANCE_COUNT" -gt 0 ]; then
        echo -e "  ${GREEN}✓ $REBALANCE_COUNT rebalancing events${NC}"
        grep "rebalancing_triggered" logs/polytrader.log 2>/dev/null | grep "$(date +%Y-%m-%d)" | tail -3
    else
        echo "  ℹ No rebalancing events today (normal if just started)"
    fi
    echo ""
    
    # Category Violations
    echo -e "${YELLOW}[4] Category Limit Violations (today):${NC}"
    VIOLATIONS=$(grep "category_exposure_exceeded" logs/polytrader.log 2>/dev/null | grep "$(date +%Y-%m-%d)" | wc -l | tr -d ' ')
    if [ "$VIOLATIONS" -gt 0 ]; then
        echo -e "  ${RED}⚠ $VIOLATIONS violations detected${NC}"
        grep "category_exposure_exceeded" logs/polytrader.log 2>/dev/null | grep "$(date +%Y-%m-%d)" | tail -3
    else
        echo -e "  ${GREEN}✓ No violations${NC}"
    fi
    echo ""
    
    # Performance Metrics
    echo -e "${YELLOW}[5] Performance Metrics:${NC}"
    
    # Average optimization time
    AVG_TIME=$(grep "hrp_optimization" logs/polytrader.log 2>/dev/null | grep "$(date +%Y-%m-%d)" | \
        awk -F'=' '{print $NF}' | awk '{sum+=$1; n++} END {if(n>0) printf "%.2f", sum/n; else print "N/A"}')
    if [ "$AVG_TIME" != "N/A" ]; then
        echo "  • Avg optimization time: ${AVG_TIME}ms"
    else
        echo "  • Avg optimization time: N/A (no data yet)"
    fi
    
    # Latest portfolio variance
    VARIANCE=$(grep "portfolio_variance" logs/polytrader.log 2>/dev/null | tail -1 | awk '{print $NF}')
    if [ -n "$VARIANCE" ]; then
        echo "  • Latest portfolio variance: $VARIANCE"
    else
        echo "  • Portfolio variance: N/A"
    fi
    
    # Order count
    ORDER_COUNT=$(grep "hrp_reweighting_completed" logs/polytrader.log 2>/dev/null | grep "$(date +%Y-%m-%d)" | wc -l | tr -d ' ')
    echo "  • HRP optimizations today: $ORDER_COUNT"
    echo ""
    
    # Errors
    echo -e "${YELLOW}[6] Errors (today):${NC}"
    ERROR_COUNT=$(grep -i "error\|fail" logs/polytrader.log 2>/dev/null | grep "hrp" | grep "$(date +%Y-%m-%d)" | wc -l | tr -d ' ')
    if [ "$ERROR_COUNT" -gt 0 ]; then
        echo -e "  ${RED}✗ $ERROR_COUNT errors detected${NC}"
        grep -i "error\|fail" logs/polytrader.log 2>/dev/null | grep "hrp" | grep "$(date +%Y-%m-%d)" | tail -3
    else
        echo -e "  ${GREEN}✓ No errors${NC}"
    fi
    echo ""
    
    echo "=========================================="
    echo "Press Ctrl+C to exit | Refreshing in 10s..."
    echo "=========================================="
    
    sleep 10
done
