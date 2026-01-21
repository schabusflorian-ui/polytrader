#!/bin/bash
# Agent 13 Alert System
# Run this periodically (e.g., via cron every 15 minutes)

LOG_FILE="logs/polytrader.log"
ALERT_LOG="logs/agent13_alerts.log"

# Colors for terminal output
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Function to log alert
log_alert() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ALERT: $1" | tee -a "$ALERT_LOG"
}

# Function to send notification (customize for your system)
send_notification() {
    # Example: send to Slack, email, PagerDuty, etc.
    # For now, just log it
    log_alert "$1"
    
    # Uncomment and customize for your notification system:
    # curl -X POST -H 'Content-type: application/json' \
    #   --data "{\"text\":\"Agent 13 Alert: $1\"}" \
    #   YOUR_SLACK_WEBHOOK_URL
}

echo "Checking Agent 13 alerts..."

# Check 1: HRP errors
ERROR_COUNT=$(grep -i "hrp.*error\|hrp.*fail" "$LOG_FILE" 2>/dev/null | grep "$(date +%Y-%m-%d)" | wc -l | tr -d ' ')
if [ "$ERROR_COUNT" -gt 0 ]; then
    send_notification "🚨 CRITICAL: $ERROR_COUNT HRP errors detected today"
fi

# Check 2: Slow optimization (>50ms)
SLOW_COUNT=$(grep "hrp_optimization" "$LOG_FILE" 2>/dev/null | grep "$(date +%Y-%m-%d)" | \
    awk -F'=' '{if ($NF > 50) count++} END {print count+0}')
if [ "$SLOW_COUNT" -gt 5 ]; then
    send_notification "⚠️  WARNING: $SLOW_COUNT slow optimizations (>50ms) today"
fi

# Check 3: Excessive category violations
VIOLATION_COUNT=$(grep "category_exposure_exceeded" "$LOG_FILE" 2>/dev/null | grep "$(date +%Y-%m-%d)" | wc -l | tr -d ' ')
if [ "$VIOLATION_COUNT" -gt 10 ]; then
    send_notification "⚠️  WARNING: $VIOLATION_COUNT category violations today (threshold: 10)"
fi

# Check 4: No HRP activity (should happen at least once per hour during trading)
LAST_HRP=$(grep "hrp_reweighting" "$LOG_FILE" 2>/dev/null | tail -1 | awk '{print $1, $2}')
if [ -n "$LAST_HRP" ]; then
    LAST_TIMESTAMP=$(date -j -f "%Y-%m-%d %H:%M:%S" "$LAST_HRP" +%s 2>/dev/null || echo 0)
    CURRENT_TIMESTAMP=$(date +%s)
    HOURS_SINCE=$(( ($CURRENT_TIMESTAMP - $LAST_TIMESTAMP) / 3600 ))
    
    # Check if it's trading hours (9am-4pm EST, adjust as needed)
    CURRENT_HOUR=$(date +%H)
    if [ "$CURRENT_HOUR" -ge 9 ] && [ "$CURRENT_HOUR" -le 16 ]; then
        if [ "$HOURS_SINCE" -gt 2 ]; then
            send_notification "⚠️  WARNING: No HRP activity for $HOURS_SINCE hours during trading hours"
        fi
    fi
fi

# Check 5: High portfolio variance
VARIANCE=$(grep "portfolio_variance_calculated" "$LOG_FILE" 2>/dev/null | tail -1 | awk '{print $NF}')
if [ -n "$VARIANCE" ]; then
    # Check if variance > 0.05 (5%)
    HIGH_VARIANCE=$(echo "$VARIANCE > 0.05" | bc -l 2>/dev/null || echo 0)
    if [ "$HIGH_VARIANCE" -eq 1 ]; then
        send_notification "⚠️  WARNING: High portfolio variance detected: $VARIANCE"
    fi
fi

# Check 6: Rebalancing not happening
DAYS_SINCE_REBALANCE=$(grep "rebalance_recorded" "$LOG_FILE" 2>/dev/null | tail -1 | \
    awk '{print $1}' | xargs -I {} bash -c 'echo $(( ($(date +%s) - $(date -j -f "%Y-%m-%d" {} +%s 2>/dev/null || echo $(date +%s))) / 86400 ))')
if [ -n "$DAYS_SINCE_REBALANCE" ] && [ "$DAYS_SINCE_REBALANCE" -gt 8 ]; then
    send_notification "⚠️  WARNING: No rebalancing for $DAYS_SINCE_REBALANCE days (expected: ~7 days)"
fi

echo "Alert check complete. Check $ALERT_LOG for details."
