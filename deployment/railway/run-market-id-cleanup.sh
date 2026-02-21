#!/bin/bash
# One-off migration to convert hex market IDs to numeric IDs
# Run on Railway with: railway run bash deployment/railway/run-market-id-cleanup.sh

set -e
echo "=== Market ID Cleanup Migration ==="
echo "This converts hex condition IDs (0x...) to numeric market IDs"
echo ""

# Run the cleanup script with auto-confirm
echo "y" | python3 scripts/cleanup_invalid_markets.py --cleanup --batch-size 100 --delay 0.5
