#!/bin/bash
# Hourly new market discovery script for Polytrader
# Discovers all new markets from Gamma API, even those without trades

# Set up paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
export PYTHONPATH=src:$PYTHONPATH

# Create logs directory if it doesn't exist
mkdir -p logs

# Run discovery with date-stamped log
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="logs/market_discovery_${TIMESTAMP}.log"

echo "Starting hourly market discovery: $(date)" >> "$LOG_FILE"

# Fixed path: script is in scripts/data/discover/
python3 scripts/data/discover/discover_new_markets_hourly.py --limit 2000 >> "$LOG_FILE" 2>&1

EXIT_CODE=$?

echo "Discovery completed: $(date)" >> "$LOG_FILE"
echo "Exit code: $EXIT_CODE" >> "$LOG_FILE"

# Keep only last 30 days of discovery logs
find logs -name "market_discovery_*.log" -mtime +30 -delete

# Optional: Send status to monitoring
# if [ $EXIT_CODE -eq 0 ]; then
#     curl -X POST http://monitoring/status -d "market_discovery=success"
# else
#     curl -X POST http://monitoring/alert -d "market_discovery=failed"
# fi

exit $EXIT_CODE
