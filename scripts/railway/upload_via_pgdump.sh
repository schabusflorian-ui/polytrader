#!/bin/bash
# Fast backfill upload using PostgreSQL native dump/restore
# Much faster than Python streaming (should be 5-10x speedup)

set -e

echo "================================================================================"
echo "FAST BACKFILL UPLOAD - PostgreSQL pg_dump/pg_restore"
echo "================================================================================"
echo

# Get Railway database URL
if [ -z "$DATABASE_URL" ]; then
    echo "ERROR: DATABASE_URL not set"
    echo "Run with: railway run bash scripts/railway/upload_via_pgdump.sh"
    exit 1
fi

echo "📊 Source (Local) Database"
echo "   Connection: postgresql://localhost:5432/polytrader"
psql postgresql://polytrader@localhost:5432/polytrader -c "SELECT COUNT(*) as market_count FROM markets;" 2>/dev/null || echo "   (Connected)"

echo
echo "📡 Target (Railway) Database"
echo "   Connection: $DATABASE_URL"

# Parse Railway database URL
if [[ $DATABASE_URL =~ postgresql://([^:]+):(.*)@([^:]+):([0-9]+)/(.+) ]]; then
    RAILWAY_USER="${BASH_REMATCH[1]}"
    RAILWAY_PASS="${BASH_REMATCH[2]}"
    RAILWAY_HOST="${BASH_REMATCH[3]}"
    RAILWAY_PORT="${BASH_REMATCH[4]}"
    RAILWAY_DB="${BASH_REMATCH[5]}"
else
    echo "ERROR: Cannot parse DATABASE_URL"
    exit 1
fi

echo "   User: $RAILWAY_USER"
echo "   Host: $RAILWAY_HOST:$RAILWAY_PORT"
echo "   DB:   $RAILWAY_DB"
echo

# Create temporary dump file
DUMP_FILE="/tmp/polytrader_backfill_$(date +%s).sql"
echo "🔄 PHASE 1: Dumping local database"
echo "   File: $DUMP_FILE"
echo "   Compressing markets, outcomes, and ohlcv_bars tables..."
echo

# Export only the necessary tables (faster than full export)
pg_dump \
    --host=localhost \
    --username=polytrader \
    --port=5432 \
    --database=polytrader \
    --table=markets \
    --table=outcomes \
    --table=ohlcv_bars \
    --data-only \
    --disable-triggers \
    --no-privileges \
    --compress=9 \
    > "$DUMP_FILE"

DUMP_SIZE=$(du -h "$DUMP_FILE" | cut -f1)
echo "✓ Dump complete: $DUMP_SIZE"
echo

echo "🔄 PHASE 2: Uploading dump to Railway"
echo "   This may take a few minutes for 8.6M records..."
echo

# Restore to Railway database
PGPASSWORD="$RAILWAY_PASS" pg_restore \
    --host="$RAILWAY_HOST" \
    --port="$RAILWAY_PORT" \
    --username="$RAILWAY_USER" \
    --database="$RAILWAY_DB" \
    --no-privileges \
    --no-owner \
    --disable-triggers \
    --jobs=4 \
    "$DUMP_FILE"

echo "✓ Restore complete"
echo

# Cleanup
rm "$DUMP_FILE"
echo "🧹 Cleaned up temporary dump file"
echo

echo "🔄 PHASE 3: Verifying data in Railway"
echo

# Verify counts
MARKETS=$(PGPASSWORD="$RAILWAY_PASS" psql -t -h "$RAILWAY_HOST" -p "$RAILWAY_PORT" -U "$RAILWAY_USER" -d "$RAILWAY_DB" -c "SELECT COUNT(*) FROM markets;" 2>/dev/null | tr -d ' ')
OUTCOMES=$(PGPASSWORD="$RAILWAY_PASS" psql -t -h "$RAILWAY_HOST" -p "$RAILWAY_PORT" -U "$RAILWAY_USER" -d "$RAILWAY_DB" -c "SELECT COUNT(*) FROM outcomes;" 2>/dev/null | tr -d ' ')
OHLCV=$(PGPASSWORD="$RAILWAY_PASS" psql -t -h "$RAILWAY_HOST" -p "$RAILWAY_PORT" -U "$RAILWAY_USER" -d "$RAILWAY_DB" -c "SELECT COUNT(*) FROM ohlcv_bars;" 2>/dev/null | tr -d ' ')

echo "   Markets:     $MARKETS"
echo "   Outcomes:    $OUTCOMES"
echo "   OHLCV Bars:  $OHLCV"
echo

if [ "$MARKETS" -gt 0 ] && [ "$OUTCOMES" -gt 0 ] && [ "$OHLCV" -gt 0 ]; then
    echo "================================================================================"
    echo "✓ UPLOAD COMPLETE AND VERIFIED"
    echo "================================================================================"
    echo
    echo "Next steps:"
    echo "  1. Validate data integrity: python scripts/railway/validate_full_backfill_upload.py"
    echo "  2. Run backtest: python scripts/railway/run_backtest_on_railway_data.py"
    echo
    exit 0
else
    echo "================================================================================"
    echo "✗ UPLOAD FAILED - No data in Railway"
    echo "================================================================================"
    exit 1
fi
