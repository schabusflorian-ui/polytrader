# Full Backfill Data Upload to Railway

## Current Status

✅ **Complete:**
- Local database analyzed: 296,093 markets, 559,783 outcomes, 7,777,944 OHLCV bars
- Extraction scripts created for full backfill
- Upload scripts with idempotent UPSERT operations written
- Q4 2024 data (2,216 markets, 456,540 bars) extracted and in git

❌ **Blocked:** Full backfill upload due to network isolation between local machine and Railway

## The Challenge

**Problem:** Railway's PostgreSQL database (`postgres.railway.internal`) is only accessible from within Railway's Docker network. When trying to connect from the local machine, the hostname doesn't resolve.

```
psycopg2.OperationalError: could not translate host name
"postgres.railway.internal" to address: nodename nor servname provided
```

## Solutions

### Option 1: Public Database Connection (Simplest)
Railway can provide an external connection to PostgreSQL. Check your Railway dashboard:

1. Go to your Railway project → PostgreSQL service
2. Look for "Connect" tab or "Public URL"
3. This will give you a connection string like: `postgresql://user:password@host.railway.app:5432/database`
4. Use this URL with the upload scripts

**If available:**
```bash
export DATABASE_URL="postgresql://user:pass@host.railway.app:5432/railway"
python3 scripts/railway/extract_upload_chunked.py
```

### Option 2: SSH Tunnel via Railway CLI
If Railway CLI supports port forwarding:

```bash
# In one terminal:
railway run psql -l  # Test command through tunnel

# Then run upload with forwarded port:
python3 scripts/railway/upload_backfill_direct.py
```

### Option 3: Database Dump and Import
For smaller subsets of data:

```bash
# Export from local
pg_dump -h localhost -U polytrader -d polytrader \
  --data-only \
  --table markets \
  --table outcomes \
  --table ohlcv_bars \
  --no-privileges \
  --no-owner \
  > backfill_data.sql

# Then import to Railway (requires public connection)
psql $RAILWAY_DATABASE_URL < backfill_data.sql
```

### Option 4: Disk Space & Staged Upload
If you have access to more disk space:

1. Extract all data locally
2. Upload via Railway's file upload or object storage
3. Import from Railway service using built-in scripts

## Available Scripts

### Full Backfill Extraction
```bash
python3 scripts/railway/extract_full_backfill.py
```
Extracts all 296k markets and 7.7M bars to JSONL files (~1.6GB)

### Upload Methods

**Direct Stream (Requires DB Connectivity):**
```bash
python3 scripts/railway/upload_backfill_direct.py
```
Reads from local, writes to Railway. No intermediate files.

**Chunked Processing (Disk-Friendly):**
```bash
export RAILWAY_DATABASE_URL="postgresql://..."
python3 scripts/railway/extract_upload_chunked.py
```
Extracts in 500k bar chunks, uploads each, deletes. Keeps disk usage <500MB.

**SQL COPY (PostgreSQL Native):**
```bash
bash scripts/railway/copy_backfill_sql.sh
```
Uses `\COPY` for native PostgreSQL streaming.

## Q4 2024 Data (Ready to Deploy)

Q4 2024 data is already committed to git:
- `data_exports/q4_2024/markets.jsonl.gz` (561 KB)
- `data_exports/q4_2024/outcomes.jsonl.gz` (221 KB)
- `data_exports/q4_2024/ohlcv_bars.jsonl.gz` (7.6 MB)
- `data_exports/q4_2024/metadata.json`

This can be deployed immediately for backtest validation.

## Recommended Path Forward

1. **Check for Public Database Access**
   - Go to Railway dashboard → PostgreSQL → Check for public connection URL
   - If available, use Option 1 above

2. **If No Public Access**
   - Proceed with Q4 2024 backtest (already ready)
   - After confirming Kelly fixes work with Q4 data
   - Then address full backfill separately

3. **Full Backfill Upload Requirements**
   - Requires either: public DB URL, SSH tunnel, or additional disk space
   - Estimated time: 30-60 minutes once connectivity is established
   - Data size: ~1.6GB intermediate, requires 2GB+ free disk

## Testing

To verify backfill upload before committing:

```bash
# Create test database
createdb polytrader_test

# Extract subset (first 1000 markets)
python3 scripts/railway/extract_full_backfill.py  # Edit to limit markets

# Upload to test
RAILWAY_DATABASE_URL="..." python3 scripts/railway/upload_backfill_direct.py

# Verify
psql $RAILWAY_DATABASE_URL -c "SELECT COUNT(*) FROM markets"
```

## Notes

- All upload scripts use idempotent UPSERT (safe to retry)
- Progress is tracked and resumable
- Batch sizes optimized: 500 markets, 1000 outcomes, 5000 bars
- Statement timeouts set to 600s for large uploads
- Foreign key constraints preserved
