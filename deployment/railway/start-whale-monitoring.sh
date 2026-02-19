#!/bin/bash
# Whale Monitoring Service Startup Script
# This script runs migrations first, then starts the whale monitoring service

set -e  # Exit on error

echo "========================================"
echo "WHALE MONITORING SERVICE"
echo "========================================"
echo "Starting at: $(date -u)"
echo ""

# Configuration (from environment or defaults)
TIER1_INTERVAL=${WHALE_TIER1_INTERVAL:-2}
TIER2_INTERVAL=${WHALE_TIER2_INTERVAL:-5}
TIER3_INTERVAL=${WHALE_TIER3_INTERVAL:-15}
ALERT_THRESHOLD=${WHALE_ALERT_THRESHOLD_USD:-10000}

echo "Configuration:"
echo "  - Tier 1 (HOT) interval:  ${TIER1_INTERVAL} minutes"
echo "  - Tier 2 (WARM) interval: ${TIER2_INTERVAL} minutes"
echo "  - Tier 3 (COLD) interval: ${TIER3_INTERVAL} minutes"
echo "  - Alert threshold:        \$${ALERT_THRESHOLD}"
echo ""

# Run migrations
echo "[1/2] Running database migrations..."
python deployment/railway/run-migrations.py
MIGRATION_EXIT=$?
echo "[1/2] Migrations complete (exit code: $MIGRATION_EXIT)"
echo ""

if [ $MIGRATION_EXIT -ne 0 ]; then
    echo "ERROR: Migrations failed with exit code $MIGRATION_EXIT"
    exit $MIGRATION_EXIT
fi

# Start whale monitoring service
echo "[2/2] Starting whale monitoring service..."
echo ""
exec python scripts/core/start/start_whale_monitoring_service.py
