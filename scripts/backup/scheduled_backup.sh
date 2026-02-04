#!/bin/bash
# Scheduled Database Backup Script for Polytrader
#
# This script is designed to be run by cron or systemd timer.
# It creates backups, uploads to cloud storage, and manages retention.
#
# Usage:
#   ./scheduled_backup.sh [daily|weekly|monthly]
#
# Environment Variables (set in .env or systemd service):
#   DATABASE_URL          - PostgreSQL connection string
#   BACKUP_DIR            - Local backup directory (default: /backups)
#   BACKUP_BACKEND        - Storage backend: local, s3, gcs (default: local)
#   BACKUP_BUCKET         - S3/GCS bucket name
#   BACKUP_RETENTION_DAYS - Days to keep backups (default: 7 for daily)
#   SLACK_WEBHOOK_URL     - Slack webhook for notifications
#
# Example crontab entries:
#   # Daily backup at 2 AM UTC
#   0 2 * * * /opt/polytrader/scripts/backup/scheduled_backup.sh daily
#
#   # Weekly backup on Sunday at 3 AM UTC
#   0 3 * * 0 /opt/polytrader/scripts/backup/scheduled_backup.sh weekly
#
#   # Monthly backup on 1st at 4 AM UTC  
#   0 4 1 * * /opt/polytrader/scripts/backup/scheduled_backup.sh monthly

set -euo pipefail

# Script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

# Load environment if .env exists
if [[ -f "$PROJECT_DIR/.env" ]]; then
    export $(grep -v '^#' "$PROJECT_DIR/.env" | xargs)
fi

# Configuration with defaults
BACKUP_TYPE="${1:-daily}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
BACKUP_BACKEND="${BACKUP_BACKEND:-local}"
BACKUP_BUCKET="${BACKUP_BUCKET:-}"
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}"

# Retention policy
case "$BACKUP_TYPE" in
    daily)
        RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"
        ;;
    weekly)
        RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
        ;;
    monthly)
        RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-365}"
        ;;
    *)
        echo "Unknown backup type: $BACKUP_TYPE"
        echo "Usage: $0 [daily|weekly|monthly]"
        exit 1
        ;;
esac

# Logging
LOG_FILE="${BACKUP_DIR}/backup.log"
mkdir -p "$BACKUP_DIR"

log() {
    echo "[$(date -u '+%Y-%m-%d %H:%M:%S UTC')] $1" | tee -a "$LOG_FILE"
}

notify_slack() {
    local message="$1"
    local color="${2:-good}"
    
    if [[ -z "$SLACK_WEBHOOK_URL" ]]; then
        return
    fi
    
    curl -s -X POST "$SLACK_WEBHOOK_URL" \
        -H 'Content-Type: application/json' \
        -d "{
            \"attachments\": [{
                \"color\": \"$color\",
                \"text\": \"$message\",
                \"footer\": \"Polytrader Backup\",
                \"ts\": $(date +%s)
            }]
        }" || true
}

notify_failure() {
    local error="$1"
    log "ERROR: $error"
    notify_slack ":x: *Backup Failed*\n\`\`\`$error\`\`\`" "danger"
}

notify_success() {
    local message="$1"
    log "SUCCESS: $message"
    notify_slack ":white_check_mark: *Backup Successful*\n$message" "good"
}

# Activate virtual environment if it exists
if [[ -d "$PROJECT_DIR/.venv" ]]; then
    source "$PROJECT_DIR/.venv/bin/activate"
fi

log "Starting $BACKUP_TYPE backup..."

# Build backup command
BACKUP_CMD="python $SCRIPT_DIR/backup_database.py --output $BACKUP_DIR --type full"

if [[ "$BACKUP_BACKEND" != "local" ]]; then
    if [[ -z "$BACKUP_BUCKET" ]]; then
        notify_failure "BACKUP_BUCKET not set for $BACKUP_BACKEND backend"
        exit 1
    fi
    BACKUP_CMD="$BACKUP_CMD --backend $BACKUP_BACKEND --bucket $BACKUP_BUCKET --prefix backups/$BACKUP_TYPE/"
fi

# Run backup
if ! $BACKUP_CMD 2>&1 | tee -a "$LOG_FILE"; then
    notify_failure "Backup command failed. Check $LOG_FILE for details."
    exit 1
fi

# Cleanup old backups
log "Cleaning up backups older than $RETENTION_DAYS days..."
python "$SCRIPT_DIR/backup_database.py" --cleanup --output "$BACKUP_DIR" --retention-days "$RETENTION_DAYS" 2>&1 | tee -a "$LOG_FILE"

# Get backup stats
BACKUP_COUNT=$(find "$BACKUP_DIR" -name "polytrader_*.sql.gz" -type f | wc -l)
BACKUP_SIZE=$(du -sh "$BACKUP_DIR" 2>/dev/null | cut -f1)

notify_success "Type: $BACKUP_TYPE\nBackups retained: $BACKUP_COUNT\nTotal size: $BACKUP_SIZE\nRetention: $RETENTION_DAYS days"

log "Backup completed successfully."
