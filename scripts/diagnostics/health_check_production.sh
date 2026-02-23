#!/usr/bin/env bash
# Comprehensive health checks for Polytrader production API.
# Usage: ./scripts/diagnostics/health_check_production.sh [BASE_URL]
# Default BASE_URL: https://polytrader-production-f895.up.railway.app

set -e
BASE_URL="${1:-https://polytrader-production-f895.up.railway.app}"
TIMEOUT=25

echo "=========================================="
echo "Polytrader production health checks"
echo "Base URL: $BASE_URL"
echo "Timeout: ${TIMEOUT}s per request"
echo "=========================================="

check() {
  local path="$1"
  local name="$2"
  local url="${BASE_URL}${path}"
  echo ""
  echo "--- $name ($path) ---"
  if code=$(curl -s -o /tmp/health_response.json -w "%{http_code}" --connect-timeout 10 --max-time "$TIMEOUT" "$url" 2>/dev/null); then
    echo "HTTP $code"
    if [ -f /tmp/health_response.json ] && [ -s /tmp/health_response.json ]; then
      python3 -c "
import json, sys
try:
    d = json.load(open('/tmp/health_response.json'))
    print(json.dumps(d, indent=2)[:2000])
    if len(json.dumps(d)) > 2000:
        print('... (truncated)')
except Exception as e:
    print(open('/tmp/health_response.json').read()[:1000])
" 2>/dev/null || cat /tmp/health_response.json | head -80
    fi
  else
    echo "FAIL (timeout or connection error)"
  fi
}

check "/health/"           "Main health (status, DB, APIs, websocket)"
check "/health/ready"       "Readiness (pool, DB)"
check "/health/live"       "Liveness (app + DB)"
check "/health/database"   "Database (pool + circuit breaker)"
check "/health/apis"       "External APIs (circuit breakers)"
check "/health/diagnostic" "Trading diagnostic (signals, orders, agents, markets)"

echo ""
echo "=========================================="
echo "Done. Review HTTP codes: 200 = OK, 503 = not ready/unhealthy."
echo "=========================================="
