#!/bin/bash
# Run deduplication in batches until complete
# Each batch deletes 50,000 duplicate rows

BATCH_NUM=0
MAX_BATCHES=400  # Safety limit (~20M rows / 50k = 400 batches)

echo "==================================================================="
echo "MARKET_FLOW_METRICS DEDUPLICATION"
echo "Started at: $(date)"
echo "==================================================================="

while [ $BATCH_NUM -lt $MAX_BATCHES ]; do
    BATCH_NUM=$((BATCH_NUM + 1))
    echo ""
    echo "Batch $BATCH_NUM: Deleting up to 50,000 duplicates..."

    # Run deletion
    DELETED=$(echo "
        WITH ranked AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY
                           market_id,
                           outcome_id,
                           DATE_TRUNC('hour', timestamp) +
                           INTERVAL '5 minutes' * FLOOR(EXTRACT(MINUTE FROM timestamp) / 5)
                       ORDER BY timestamp DESC, id DESC
                   ) as rn
            FROM market_flow_metrics
        ),
        to_delete AS (
            SELECT id FROM ranked WHERE rn > 1 LIMIT 50000
        )
        DELETE FROM market_flow_metrics
        WHERE id IN (SELECT id FROM to_delete);
    " | railway connect Postgres 2>&1 | grep "DELETE" | awk '{print $2}')

    echo "  Deleted: $DELETED rows"

    # Check if we're done (no more rows deleted)
    if [ "$DELETED" == "0" ] || [ -z "$DELETED" ]; then
        echo ""
        echo "COMPLETE: No more duplicates found!"
        break
    fi

    # Progress update every 10 batches
    if [ $((BATCH_NUM % 10)) -eq 0 ]; then
        TOTAL_DELETED=$((BATCH_NUM * 50000))
        echo ""
        echo "--- Progress Update ---"
        echo "Batches completed: $BATCH_NUM"
        echo "Estimated deleted: ~$TOTAL_DELETED rows"

        # Check current table size
        SIZE=$(echo "SELECT pg_size_pretty(pg_total_relation_size('market_flow_metrics'));" | railway connect Postgres 2>&1 | grep -E '[0-9]+ [GM]B' | head -1)
        echo "Current table size: $SIZE"
        echo "----------------------"
    fi

    # Small delay to avoid overwhelming database
    sleep 2
done

echo ""
echo "==================================================================="
echo "DEDUPLICATION COMPLETE"
echo "Total batches: $BATCH_NUM"
echo "Completed at: $(date)"
echo "==================================================================="

# Final verification
echo ""
echo "Final table stats:"
echo "SELECT COUNT(*) as total_rows, pg_size_pretty(pg_total_relation_size('market_flow_metrics')) as size FROM market_flow_metrics;" | railway connect Postgres
