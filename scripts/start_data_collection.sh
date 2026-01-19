#!/bin/bash
#
# Start Cross-Platform Data Collection
#
# This script starts continuous data collection for building
# historical datasets for ML training and strategy optimization.
#

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${BLUE}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║      Cross-Platform Arbitrage Data Collection               ║${NC}"
echo -e "${BLUE}╚══════════════════════════════════════════════════════════════╝${NC}"

# Check if migration is needed
echo -e "\n${YELLOW}Checking database...${NC}"
if psql "$DATABASE_URL" -c "SELECT 1 FROM opportunity_snapshots LIMIT 1;" > /dev/null 2>&1; then
    echo -e "${GREEN}✓ Database ready${NC}"
else
    echo -e "${YELLOW}Running migration 033...${NC}"
    psql "$DATABASE_URL" -f migrations/033_add_opportunity_snapshots.sql
    echo -e "${GREEN}✓ Migration complete${NC}"
fi

# Check verified matches
echo -e "\n${YELLOW}Checking verified market matches...${NC}"
MATCH_COUNT=$(psql "$DATABASE_URL" -t -c "SELECT COUNT(*) FROM cross_platform_markets WHERE verification_status = 'verified' AND is_active = true;")
MATCH_COUNT=$(echo $MATCH_COUNT | xargs)

if [ "$MATCH_COUNT" -lt 5 ]; then
    echo -e "${YELLOW}⚠️  Warning: Only $MATCH_COUNT verified matches found${NC}"
    echo -e "${YELLOW}   Recommend having at least 10-20 matches for good data${NC}"
    echo -e "${YELLOW}   Run: python3 scripts/match_markets.py${NC}"
    read -p "Continue anyway? (y/n): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
else
    echo -e "${GREEN}✓ Found $MATCH_COUNT verified matches${NC}"
fi

# Set collection interval (default 60 seconds)
INTERVAL=${1:-60}

echo -e "\n${BLUE}Starting data collection...${NC}"
echo -e "  Collection interval: ${INTERVAL} seconds"
echo -e "  Markets monitored: ${MATCH_COUNT}"
echo -e "  Press Ctrl+C to stop\n"

# Start collection
cd "$(dirname "$0")/.."
export PYTHONPATH="${PYTHONPATH}:$(pwd)/src"

python3 -m polytrader.data.collectors.cross_platform_data_collector "$INTERVAL"
