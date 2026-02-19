#!/bin/bash
# Insider Detection Service Startup Script
# This script runs migrations first, then starts the insider detection pipeline

set -e  # Exit on error

echo "========================================"
echo "INSIDER DETECTION SERVICE"
echo "========================================"
echo "Starting at: $(date -u)"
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

# Start insider detection pipeline
echo "[2/2] Starting insider detection pipeline..."
echo ""
exec python scripts/agents/run_insider_detection_pipeline.py
