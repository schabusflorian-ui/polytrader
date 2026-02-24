#!/bin/bash
#
# Railway Environment Variable Check - factor-calculation service
#
# This script helps check and set critical environment variables
# for the factor-calculation service to prevent database connection
# pool exhaustion.
#
# Usage:
#   ./scripts/railway_env_check.sh
#

set -euo pipefail

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo "========================================="
echo "Railway Environment Variable Check"
echo "Service: factor-calculation"
echo "========================================="
echo ""

# Required environment variables
REQUIRED_VARS=(
    "DB_ASYNC_POOL_SIZE=15"
    "DB_ASYNC_MAX_OVERFLOW=10"
)

OPTIONAL_VARS=(
    "FACTOR_TIER2_MAX_CONCURRENT=20"
    "FACTOR_TIER1_MAX_CONCURRENT=10"
)

echo -e "${YELLOW}=== Critical Environment Variables ===${NC}"
echo ""
echo "The factor-calculation service requires these environment"
echo "variables to prevent database connection pool exhaustion:"
echo ""

for var in "${REQUIRED_VARS[@]}"; do
    echo -e "  ${GREEN}✓${NC} $var"
done

echo ""
echo -e "${YELLOW}=== How to Set Variables ===${NC}"
echo ""
echo "Railway CLI method (if service exists):"
echo "  railway service factor-calculation"
echo "  railway variables set DB_ASYNC_POOL_SIZE=15"
echo "  railway variables set DB_ASYNC_MAX_OVERFLOW=10"
echo "  railway restart"
echo ""
echo "Railway Dashboard method (RECOMMENDED):"
echo "  1. Open: https://railway.app"
echo "  2. Navigate: sublime-learning → production → factor-calculation"
echo "  3. Click: Variables tab"
echo "  4. Add variables:"
for var in "${REQUIRED_VARS[@]}"; do
    echo "     - $var"
done
echo "  5. Restart service"
echo ""

echo -e "${YELLOW}=== Verification Steps ===${NC}"
echo ""
echo "After setting variables and restarting:"
echo ""
echo "1. Check logs for pool size:"
echo "   railway logs --service factor-calculation | grep \"async_pool_size\""
echo "   Expected: async_pool_size=15, async_max_overflow=10"
echo ""
echo "2. Monitor next Tier 2 run (60 min after restart):"
echo "   ./scripts/monitor_phase4_deployment.sh --follow"
echo ""
echo "3. Check for connection errors:"
echo "   railway logs --service postgresql | grep \"connection reset\""
echo "   Expected: No connection errors"
echo ""

echo -e "${YELLOW}=== Why This Matters ===${NC}"
echo ""
echo "Problem:"
echo "  - Tier 2 runs 20 concurrent tasks"
echo "  - Each task needs 1 database connection"
echo "  - Default pool size: 10 + 5 = 15 connections"
echo "  - Result: 5 tasks wait/timeout → connection failures"
echo ""
echo "Solution:"
echo "  - Set DB_ASYNC_POOL_SIZE=15"
echo "  - Set DB_ASYNC_MAX_OVERFLOW=10"
echo "  - Total capacity: 15 + 10 = 25 connections"
echo "  - Result: 20 tasks + 5 headroom = smooth operation"
echo ""

echo -e "${YELLOW}=== Optional Variables ===${NC}"
echo ""
echo "These variables have working defaults but can be tuned:"
echo ""
for var in "${OPTIONAL_VARS[@]}"; do
    echo "  - $var"
done
echo ""

echo -e "${BLUE}=========================================${NC}"
echo -e "${BLUE}For detailed analysis, see:${NC}"
echo -e "${BLUE}DATABASE_CONNECTION_POOL_EXHAUSTION_ANALYSIS.md${NC}"
echo -e "${BLUE}=========================================${NC}"
echo ""
