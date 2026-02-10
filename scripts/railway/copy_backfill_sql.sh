#!/bin/bash
# Copy full backfill from local database to Railway using SQL pipes
# No intermediate files - streams data directly between databases

set -e

SOURCE_DB="postgresql://polytrader:polytrader@localhost:5432/polytrader"
TARGET_DB="${DATABASE_URL:?ERROR: DATABASE_URL not set}"

echo "================================================================================"
echo "FULL BACKFILL COPY (LOCAL DB → RAILWAY)"
echo "================================================================================"
echo ""

# Get database stats
echo "Checking source database..."
LOCAL_MARKETS=$(psql "$SOURCE_DB" -t -c "SELECT COUNT(*) FROM markets")
LOCAL_OUTCOMES=$(psql "$SOURCE_DB" -t -c "SELECT COUNT(*) FROM outcomes")
LOCAL_BARS=$(psql "$SOURCE_DB" -t -c "SELECT COUNT(*) FROM ohlcv_bars")

echo "Source database contains:"
echo "  Markets:     $LOCAL_MARKETS"
echo "  Outcomes:    $LOCAL_OUTCOMES"
echo "  OHLCV Bars:  $LOCAL_BARS"
echo ""

# Function to copy table with UPSERT
copy_table() {
    local table=$1
    local columns=$2
    local upsert_clause=$3

    echo "[COPY] $table..."

    # Extract COPY format SQL from source and pipe to target
    psql "$SOURCE_DB" -c "\COPY (SELECT * FROM $table) TO STDOUT" | \
    psql "$TARGET_DB" -c "
        BEGIN;
        SET statement_timeout = '600s';
        SET lock_timeout = '30s';
        DELETE FROM $table;
        COPY $table FROM STDIN;
        COMMIT;
    " 2>&1 | tail -5

    echo "✓ $table copied"
}

# Copy markets
echo ""
echo "[1/3] Copying markets..."
copy_table "markets" \
    "(id, slug, question, description, category, status, market_type, condition_id, start_date, end_date, resolution_date, resolved_outcome_id, volume_total, volume_24h, liquidity, created_at, updated_at)" \
    "ON CONFLICT (id) DO UPDATE SET question = EXCLUDED.question, updated_at = NOW()"

# Copy outcomes
echo ""
echo "[2/3] Copying outcomes..."
copy_table "outcomes" \
    "(id, market_id, name, clob_token_id, price, resolved_price, is_winning, created_at, updated_at)" \
    "ON CONFLICT (market_id, name) DO UPDATE SET price = EXCLUDED.price, updated_at = NOW()"

# Copy OHLCV bars (in batches to avoid memory issues)
echo ""
echo "[3/3] Copying OHLCV bars (this will take a while)..."
echo "Using batches to manage memory usage..."

BATCH_SIZE=100000
OFFSET=0
TOTAL=$LOCAL_BARS

while [ $OFFSET -lt $TOTAL ]; do
    PERCENT=$((OFFSET * 100 / TOTAL))
    echo "  OHLCV bars: $OFFSET / $TOTAL ($PERCENT%)"

    psql "$SOURCE_DB" -c "
        \COPY (
            SELECT * FROM ohlcv_bars
            ORDER BY id
            LIMIT $BATCH_SIZE OFFSET $OFFSET
        ) TO STDOUT
    " | psql "$TARGET_DB" -c "
        BEGIN;
        SET statement_timeout = '600s';
        COPY ohlcv_bars FROM STDIN;
        COMMIT;
    " > /dev/null 2>&1

    OFFSET=$((OFFSET + BATCH_SIZE))
done

echo "✓ OHLCV bars copied"

echo ""
echo "================================================================================"
echo "COPY COMPLETE"
echo "================================================================================"

# Verify counts
echo ""
echo "Verifying target database..."
RAILWAY_MARKETS=$(psql "$TARGET_DB" -t -c "SELECT COUNT(*) FROM markets")
RAILWAY_OUTCOMES=$(psql "$TARGET_DB" -t -c "SELECT COUNT(*) FROM outcomes")
RAILWAY_BARS=$(psql "$TARGET_DB" -t -c "SELECT COUNT(*) FROM ohlcv_bars")

echo "Target database now contains:"
echo "  Markets:     $RAILWAY_MARKETS (expected: $LOCAL_MARKETS)"
echo "  Outcomes:    $RAILWAY_OUTCOMES (expected: $LOCAL_OUTCOMES)"
echo "  OHLCV Bars:  $RAILWAY_BARS (expected: $LOCAL_BARS)"

# Check if counts match
if [ "$LOCAL_MARKETS" = "$RAILWAY_MARKETS" ] && \
   [ "$LOCAL_OUTCOMES" = "$RAILWAY_OUTCOMES" ] && \
   [ "$LOCAL_BARS" = "$RAILWAY_BARS" ]; then
    echo ""
    echo "✓ All data successfully copied to Railway!"
    exit 0
else
    echo ""
    echo "✗ WARNING: Row counts don't match!"
    exit 1
fi
