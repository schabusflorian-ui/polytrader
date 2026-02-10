#!/bin/bash
# Upload full backfill to Railway

# Get Railway database URL from CLI
export RAILWAY_DATABASE_URL=$(railway variables | grep "DATABASE_URL" | head -1 | sed 's/.*│ //' | sed 's/ ║.*//')

echo "Railway DATABASE_URL: $RAILWAY_DATABASE_URL"

if [ -z "$RAILWAY_DATABASE_URL" ]; then
    echo "ERROR: Could not get Railway DATABASE_URL"
    exit 1
fi

# Run the chunked upload
python3 scripts/railway/extract_upload_chunked.py
