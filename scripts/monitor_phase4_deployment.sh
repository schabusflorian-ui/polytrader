#!/bin/bash
#
# Phase 4 Deployment Monitoring Script
#
# This script helps monitor the factor-calculation service logs
# for Phase 4 optimization metrics.
#
# Usage:
#   ./scripts/monitor_phase4_deployment.sh
#   ./scripts/monitor_phase4_deployment.sh --follow  # Real-time monitoring
#

set -euo pipefail

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo "========================================="
echo "Phase 4 Deployment Monitoring"
echo "========================================="
echo ""

# Check if Railway CLI is installed
if ! command -v railway &> /dev/null; then
    echo -e "${RED}Error: Railway CLI not installed${NC}"
    echo "Install with: npm install -g @railway/cli"
    exit 1
fi

# Check if user is logged in
if ! railway whoami &> /dev/null; then
    echo -e "${RED}Error: Not logged in to Railway${NC}"
    echo "Login with: railway login"
    exit 1
fi

echo -e "${BLUE}Connected to Railway${NC}"
echo ""

# Parse arguments
FOLLOW_MODE=false
if [[ "${1:-}" == "--follow" ]]; then
    FOLLOW_MODE=true
fi

# Function to check for cache hit rate
check_cache_hit_rate() {
    echo -e "${YELLOW}=== Cache Hit Rate (Most Important Metric) ===${NC}"
    echo "Looking for cache_hit_rate_pct in logs..."
    echo ""

    if $FOLLOW_MODE; then
        railway logs -s factor-calculation | grep --line-buffered "cache_hit_rate_pct"
    else
        # Get recent logs and search
        echo "Fetching recent logs (this may take 10-15 seconds)..."
        (railway logs -s factor-calculation & sleep 10; pkill -f "railway logs") 2>&1 | \
            grep "cache_hit_rate_pct" | tail -10 || echo "No cache hit rate logs found yet"
    fi

    echo ""
    echo -e "${GREEN}Expected: 60-80% (after first run)${NC}"
    echo -e "${YELLOW}Note: First run will be 0% (no previous factors)${NC}"
    echo ""
}

# Function to check Tier 2 duration
check_tier2_duration() {
    echo -e "${YELLOW}=== Tier 2 Duration ===${NC}"
    echo "Looking for factor_tier2_run in logs..."
    echo ""

    if $FOLLOW_MODE; then
        railway logs -s factor-calculation | grep --line-buffered "factor_tier2_run"
    else
        echo "Fetching recent logs (this may take 10-15 seconds)..."
        (railway logs -s factor-calculation & sleep 10; pkill -f "railway logs") 2>&1 | \
            grep "factor_tier2_run" | tail -5 || echo "No Tier 2 run logs found yet"
    fi

    echo ""
    echo -e "${GREEN}Expected: <15 minutes (5-10 minutes ideal)${NC}"
    echo -e "${RED}Alert if: >45 minutes (no improvement)${NC}"
    echo ""
}

# Function to check latency
check_latency() {
    echo -e "${YELLOW}=== Per-Market Latency ===${NC}"
    echo "Looking for latency_p95_ms in logs..."
    echo ""

    if $FOLLOW_MODE; then
        railway logs -s factor-calculation | grep --line-buffered "latency_p95_ms"
    else
        echo "Fetching recent logs (this may take 10-15 seconds)..."
        (railway logs -s factor-calculation & sleep 10; pkill -f "railway logs") 2>&1 | \
            grep "latency_p95_ms" | tail -5 || echo "No latency logs found yet"
    fi

    echo ""
    echo -e "${GREEN}Expected: P95 <50ms${NC}"
    echo -e "${RED}Alert if: P95 >100ms${NC}"
    echo ""
}

# Function to check errors
check_errors() {
    echo -e "${YELLOW}=== Error Check ===${NC}"
    echo "Looking for errors and failed calculations..."
    echo ""

    if $FOLLOW_MODE; then
        railway logs -s factor-calculation | grep --line-buffered -E "(error|failed_count|failed)"
    else
        echo "Fetching recent logs (this may take 10-15 seconds)..."
        (railway logs -s factor-calculation & sleep 10; pkill -f "railway logs") 2>&1 | \
            grep -E "(error|failed_count)" | tail -10 || echo "No errors found (good!)"
    fi

    echo ""
    echo -e "${GREEN}Expected: <1% failed calculations${NC}"
    echo -e "${RED}Alert if: >5% failures${NC}"
    echo ""
}

# Function to check service startup
check_service_startup() {
    echo -e "${YELLOW}=== Service Startup Check ===${NC}"
    echo "Looking for service initialization..."
    echo ""

    echo "Fetching recent logs (this may take 10-15 seconds)..."
    (railway logs -s factor-calculation & sleep 10; pkill -f "railway logs") 2>&1 | \
        grep -E "(factor_calculation_service_initialized|factor_calculation_service_running|tier1_max_concurrent|tier2_max_concurrent)" | \
        tail -10 || echo "No startup logs found yet"

    echo ""
    echo -e "${GREEN}Should see: tier1_max_concurrent=10, tier2_max_concurrent=20${NC}"
    echo -e "${GREEN}Should see: incremental_updates=True${NC}"
    echo ""
}

# Main monitoring logic
if $FOLLOW_MODE; then
    echo -e "${BLUE}=========================================${NC}"
    echo -e "${BLUE}Real-Time Monitoring Mode${NC}"
    echo -e "${BLUE}Press Ctrl+C to stop${NC}"
    echo -e "${BLUE}=========================================${NC}"
    echo ""
    echo "Watching for key metrics..."
    echo ""

    railway logs -s factor-calculation --follow | \
        grep --line-buffered -E "(cache_hit_rate_pct|factor_tier[12]_run|latency_p95_ms|error|failed_count|factor_calculation_service_initialized)"
else
    echo -e "${BLUE}=========================================${NC}"
    echo -e "${BLUE}Snapshot Mode${NC}"
    echo -e "${BLUE}=========================================${NC}"
    echo ""

    # Run all checks
    check_service_startup
    echo ""
    echo "----------------------------------------"
    echo ""

    check_cache_hit_rate
    echo ""
    echo "----------------------------------------"
    echo ""

    check_tier2_duration
    echo ""
    echo "----------------------------------------"
    echo ""

    check_latency
    echo ""
    echo "----------------------------------------"
    echo ""

    check_errors

    echo ""
    echo -e "${BLUE}=========================================${NC}"
    echo -e "${BLUE}Monitoring Complete${NC}"
    echo -e "${BLUE}=========================================${NC}"
    echo ""
    echo "To monitor in real-time, run:"
    echo "  ./scripts/monitor_phase4_deployment.sh --follow"
    echo ""
    echo "Or manually:"
    echo "  railway logs -s factor-calculation --follow"
    echo ""
fi
