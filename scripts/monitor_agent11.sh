#!/bin/bash
#
# Agent 11: Real-Time Monitoring Dashboard
#
# This script provides a live monitoring dashboard for Agent 11 features.
# Run this after deployment to watch the system in real-time.
#

set -e

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color
BOLD='\033[1m'

# Log file location
LOG_FILE="/var/log/polytrader.log"
if [ ! -f "$LOG_FILE" ]; then
    LOG_FILE="logs/polytrader.log"
fi

# API endpoint
API_URL="${API_URL:-http://localhost:8000}"

# Clear screen and show header
clear_and_header() {
    clear
    echo -e "${BOLD}╔══════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BOLD}║                                                              ║${NC}"
    echo -e "${BOLD}║         Agent 11: Real-Time Monitoring Dashboard            ║${NC}"
    echo -e "${BOLD}║                                                              ║${NC}"
    echo -e "${BOLD}╚══════════════════════════════════════════════════════════════╝${NC}"
    echo ""
    echo -e "${CYAN}Updated: $(date '+%Y-%m-%d %H:%M:%S')${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
}

# Check if service is running
check_service() {
    if curl -s "$API_URL/health" > /dev/null 2>&1; then
        echo -e "${GREEN}✅ API Service: RUNNING${NC}"
        return 0
    else
        echo -e "${RED}❌ API Service: DOWN${NC}"
        return 1
    fi
}

# Get API status
get_api_status() {
    local health=$(curl -s "$API_URL/health" 2>/dev/null || echo "{}")
    local mode=$(echo "$health" | jq -r '.trading_mode // "unknown"')
    
    if [ "$mode" == "paper" ]; then
        echo -e "${GREEN}📊 Trading Mode: PAPER (Safe Testing)${NC}"
    elif [ "$mode" == "live" ]; then
        echo -e "${YELLOW}⚠️  Trading Mode: LIVE (Real Money)${NC}"
    else
        echo -e "${RED}❌ Trading Mode: UNKNOWN${NC}"
    fi
}

# Get correlation stats
get_correlation_stats() {
    local corr=$(curl -s "$API_URL/api/risk/correlations" 2>/dev/null || echo "{}")
    
    echo -e "${BOLD}📈 Correlation Statistics:${NC}"
    
    local enabled=$(echo "$corr" | jq -r '.enabled // false')
    if [ "$enabled" == "true" ]; then
        echo -e "   Status: ${GREEN}ENABLED ✅${NC}"
    else
        echo -e "   Status: ${RED}DISABLED ❌${NC}"
        return
    fi
    
    local markets=$(echo "$corr" | jq -r '.num_markets // 0')
    local high_corr=$(echo "$corr" | jq -r '.high_correlation_pairs // 0')
    local portfolio_var=$(echo "$corr" | jq -r '.portfolio_variance // 0')
    local max_var=$(echo "$corr" | jq -r '.config.max_portfolio_variance // 0.0625')
    local last_update=$(echo "$corr" | jq -r '.last_updated // "never"')
    
    echo -e "   Markets tracked: ${CYAN}$markets${NC}"
    echo -e "   High correlation pairs: ${YELLOW}$high_corr${NC}"
    echo -e "   Portfolio variance: ${BLUE}$portfolio_var${NC} (max: $max_var)"
    
    # Check if variance is within limits
    if (( $(echo "$portfolio_var < $max_var" | bc -l) )); then
        echo -e "   Variance status: ${GREEN}✅ Within limits${NC}"
    else
        echo -e "   Variance status: ${RED}⚠️  EXCEEDED${NC}"
    fi
    
    echo -e "   Last updated: ${CYAN}${last_update:0:19}${NC}"
}

# Get recent position reductions
get_position_reductions() {
    echo ""
    echo -e "${BOLD}📉 Position Reductions (Last Hour):${NC}"
    
    local count=$(grep "position_size_reduced" "$LOG_FILE" 2>/dev/null | tail -100 | wc -l | tr -d ' ')
    
    if [ "$count" -gt 0 ]; then
        echo -e "   Total reductions: ${YELLOW}$count${NC}"
        
        # Count by reason
        echo -e "   ${BOLD}By reason:${NC}"
        grep "position_size_reduced" "$LOG_FILE" 2>/dev/null | tail -100 | \
            grep -oE "reason=[a-z_]+" | sort | uniq -c | \
            awk '{printf "      %s: %d\n", $2, $1}' | sed 's/reason=//' || true
    else
        echo -e "   ${CYAN}No reductions in last hour${NC}"
    fi
}

# Get systemic risk alerts
get_systemic_risk() {
    echo ""
    echo -e "${BOLD}🚨 Systemic Risk Alerts (Last Hour):${NC}"
    
    local contagion_count=$(grep "high_contagion_risk" "$LOG_FILE" 2>/dev/null | tail -100 | wc -l | tr -d ' ')
    local importance_count=$(grep "systemically_important_market" "$LOG_FILE" 2>/dev/null | tail -100 | wc -l | tr -d ' ')
    
    echo -e "   High contagion alerts: ${YELLOW}$contagion_count${NC}"
    echo -e "   Important market detections: ${CYAN}$importance_count${NC}"
    
    if [ "$contagion_count" -gt 0 ]; then
        echo -e "   ${BOLD}Recent contagion events:${NC}"
        grep "high_contagion_risk" "$LOG_FILE" 2>/dev/null | tail -3 | \
            grep -oE "market=[a-zA-Z0-9_-]+ contagion_score=[0-9.]+" | \
            sed 's/market=//' | sed 's/contagion_score=/score: /' | \
            awk '{printf "      Market: %s, Score: %s\n", $1, $3}' || true
    fi
}

# Get arbitrage opportunities
get_arbitrage() {
    echo ""
    echo -e "${BOLD}💰 Arbitrage Opportunities (Last Hour):${NC}"
    
    local count=$(grep "correlation_arbitrage_opportunity" "$LOG_FILE" 2>/dev/null | tail -100 | wc -l | tr -d ' ')
    
    if [ "$count" -gt 0 ]; then
        echo -e "   Opportunities found: ${GREEN}$count${NC}"
        echo -e "   ${BOLD}Recent opportunities:${NC}"
        grep "correlation_arbitrage_opportunity" "$LOG_FILE" 2>/dev/null | tail -3 | \
            grep -oE "mispricing=[0-9.]+ signal=[A-Z_]+" | \
            awk '{printf "      Mispricing: %s, Signal: %s\n", $1, $2}' | \
            sed 's/mispricing=//' | sed 's/signal=//' || true
    else
        echo -e "   ${CYAN}No opportunities found${NC}"
    fi
}

# Get performance metrics
get_performance() {
    echo ""
    echo -e "${BOLD}⚡ Performance Metrics:${NC}"
    
    # Calculate average calculation time
    local avg_time=$(grep "portfolio_variance_calculated\|duration_ms=" "$LOG_FILE" 2>/dev/null | \
        tail -100 | grep -oE "duration_ms=[0-9.]+" | \
        awk -F= '{sum+=$2; n++} END {if(n>0) printf "%.2f", sum/n; else print "N/A"}')
    
    if [ "$avg_time" != "N/A" ]; then
        echo -e "   Avg calculation time: ${BLUE}${avg_time}ms${NC}"
        
        # Performance indicator
        if (( $(echo "$avg_time < 50" | bc -l 2>/dev/null || echo 0) )); then
            echo -e "   Performance: ${GREEN}✅ Excellent (<50ms)${NC}"
        elif (( $(echo "$avg_time < 100" | bc -l 2>/dev/null || echo 0) )); then
            echo -e "   Performance: ${YELLOW}⚠️  Good (<100ms)${NC}"
        else
            echo -e "   Performance: ${RED}❌ Slow (>100ms)${NC}"
        fi
    else
        echo -e "   ${CYAN}No performance data yet${NC}"
    fi
}

# Get error count
get_errors() {
    echo ""
    echo -e "${BOLD}❌ Errors (Last Hour):${NC}"
    
    local error_count=$(grep -i "error.*correlation\|error.*systemic\|error.*variance" "$LOG_FILE" 2>/dev/null | tail -100 | wc -l | tr -d ' ')
    
    if [ "$error_count" -eq 0 ]; then
        echo -e "   ${GREEN}✅ No errors detected${NC}"
    else
        echo -e "   ${RED}⚠️  $error_count errors found${NC}"
        echo -e "   ${BOLD}Recent errors:${NC}"
        grep -i "error.*correlation\|error.*systemic\|error.*variance" "$LOG_FILE" 2>/dev/null | \
            tail -3 | cut -c1-80 | sed 's/^/      /' || true
    fi
}

# Get live log tail
get_live_tail() {
    echo ""
    echo -e "${BOLD}📝 Live Log (Last 5 entries):${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    
    tail -5 "$LOG_FILE" 2>/dev/null | \
        grep -E "correlation|systemic|variance|arbitrage" | \
        cut -c1-78 | sed 's/^/   /' || echo "   (No recent activity)"
}

# Show monitoring tips
show_tips() {
    echo ""
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${BOLD}💡 Quick Commands:${NC}"
    echo -e "   ${CYAN}./MONITORING_QUERIES.sh${NC} - Detailed analysis"
    echo -e "   ${CYAN}tail -f $LOG_FILE | grep correlation${NC} - Live correlation logs"
    echo -e "   ${CYAN}curl $API_URL/api/risk/correlations | jq${NC} - Full correlation data"
    echo ""
    echo -e "${MAGENTA}Press Ctrl+C to exit${NC}"
}

# Main monitoring loop
monitor_loop() {
    while true; do
        clear_and_header
        
        check_service || {
            echo ""
            echo -e "${RED}Service is down. Retrying in 5 seconds...${NC}"
            sleep 5
            continue
        }
        
        get_api_status
        echo ""
        get_correlation_stats
        get_position_reductions
        get_systemic_risk
        get_arbitrage
        get_performance
        get_errors
        get_live_tail
        show_tips
        
        # Update every 5 seconds
        sleep 5
    done
}

# Start monitoring
echo ""
echo "Starting Agent 11 monitoring dashboard..."
echo "Monitoring log file: $LOG_FILE"
echo "API endpoint: $API_URL"
echo ""
sleep 2

monitor_loop
