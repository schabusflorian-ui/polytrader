#!/bin/bash
# Continuous data collection script for Polytrader
# Collects trades every 5 minutes and saves to database

# Set up paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
export PYTHONPATH=src:$PYTHONPATH

# Create logs directory if it doesn't exist
mkdir -p logs

# Run collection with date-stamped log
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
python3 scripts/collect_trades_to_db.py --trades 10000 --interval 5m >> logs/trades_collection_${TIMESTAMP}.log 2>&1

# Keep only last 7 days of logs
find logs -name "trades_collection_*.log" -mtime +7 -delete

# Optional: Send status to monitoring
# curl -X POST http://monitoring/status -d "trades_collected=$(tail -1 logs/trades_collection_${TIMESTAMP}.log)"
