# Database Maintenance Scripts

These scripts implement the database optimizations identified in the comprehensive analysis.

## Overview

- **Phase 1**: Safe wins (kill idle transactions + VACUUM)
- **Phase 2**: Remove unused indexes (2.1 GB freed)
- **Verify Health**: Check database health metrics

---

## Phase 1: Safe Wins (IMMEDIATE - Zero Risk)

**Goal**: Reclaim space and improve performance without touching data.

**What it does**:
1. Kills idle-in-transaction connections older than 5 minutes
2. Runs VACUUM ANALYZE on key tables (orderbook_snapshots, ohlcv_bars, strategy_results, flow_metrics)
3. Reports dead rows, cache hit rate, and connection pool status

**How to run**:
```bash
# From project root
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/phase1_database_cleanup.sql'
```

**Expected results**:
- Dead rows: 390.7K → <10K
- Cache hit rate: 57.84% → 65-70% (Phase 1 only, Phase 2 will push to 90%+)
- Idle-in-transaction connections: 7 → 0
- Space reclaimed: ~500 MB

**Rollback**: N/A (VACUUM is safe, connection kills are temporary)

---

## Phase 2: Remove Unused Indexes (LOW RISK)

**Goal**: Free 2.1 GB from never-used indexes.

**What it does**:
1. Verifies indexes have 0 scans before dropping
2. Drops 4 unused indexes:
   - `idx_strategy_results_confidence` (897.5 MB)
   - `idx_strategy_results_conditions_gin` (161.5 MB)
   - `idx_orderbook_snapshots_bids_gin` (535.4 MB)
   - `idx_orderbook_snapshots_asks_gin` (493.7 MB)
3. Verifies indexes were dropped successfully

**How to run**:
```bash
# IMPORTANT: Run Phase 1 first to VACUUM before dropping indexes
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/phase1_database_cleanup.sql'

# Then run Phase 2
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/phase2_drop_unused_indexes.sql'
```

**Expected results**:
- Disk space freed: 2.1 GB
- Cache hit rate: 70% → 90%+ (freed space available for hot data)
- Faster writes: Fewer indexes to update on INSERT/UPDATE

**Rollback**:
If these indexes are needed in the future, rebuild them (5-10 minutes each):
```sql
CREATE INDEX CONCURRENTLY idx_strategy_results_confidence
    ON strategy_results (confidence DESC);

CREATE INDEX CONCURRENTLY idx_strategy_results_conditions_gin
    ON strategy_results USING GIN (market_conditions);

CREATE INDEX CONCURRENTLY idx_orderbook_snapshots_bids_gin
    ON orderbook_snapshots USING GIN (bids);

CREATE INDEX CONCURRENTLY idx_orderbook_snapshots_asks_gin
    ON orderbook_snapshots USING GIN (asks);
```

---

## Verify Database Health

**Goal**: Check database health metrics after optimizations.

**What it does**:
1. Reports cache hit rate (target: >90%)
2. Reports dead rows by table (target: <10% dead row ratio)
3. Reports connection pool status (target: <70% utilized)
4. Reports idle-in-transaction connections (target: 0)
5. Reports unused indexes (size > 100 MB)
6. Reports largest tables
7. Reports long-running queries (>5 seconds)

**How to run**:
```bash
# Run anytime to check database health
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/verify_database_health.sql'
```

**Expected metrics after Phase 1 + Phase 2**:
- ✅ Cache hit rate: 90%+
- ✅ Dead rows: <10% per table
- ✅ Connection pool: <50% utilized
- ✅ Idle-in-transaction: 0 connections
- ✅ Unused indexes: Only small indexes (<100 MB)

---

## Recommended Execution Order

### Step 1: Baseline Health Check
```bash
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/verify_database_health.sql'
```
Save the output for comparison.

### Step 2: Phase 1 (Immediate)
```bash
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/phase1_database_cleanup.sql'
```
Expected time: <5 minutes

### Step 3: Verify Improvements
```bash
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/verify_database_health.sql'
```
Compare cache hit rate and dead rows.

### Step 4: Phase 2 (This Week)
```bash
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/phase2_drop_unused_indexes.sql'
```
Expected time: <1 minute (DROP INDEX is instant)

### Step 5: Final Health Check
```bash
railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/verify_database_health.sql'
```
Should show 90%+ cache hit rate.

---

## Monitoring After Optimizations

**Add these alerts to Railway or monitoring dashboard:**

1. **Cache hit rate < 85%**
   - Alert: Database cache efficiency degraded
   - Action: Check for new large tables or memory pressure

2. **Idle-in-transaction connections > 5 for >5 minutes**
   - Alert: Transactions blocking VACUUM
   - Action: Kill connections, investigate code patterns

3. **Connection pool > 70% utilized**
   - Alert: Connection pool congestion
   - Action: Review slow queries, check for connection leaks

4. **Dead row ratio > 10% on any table**
   - Alert: VACUUM not running successfully
   - Action: Check for idle-in-transaction connections

---

## Phase 3 & 4 (Future)

**Phase 3**: Add retention policy for strategy_results (archive to S3, keep 90 days in hot DB)
- **Status**: Not yet implemented
- **Impact**: Free ~7 GB additional space
- **Risk**: MEDIUM (requires S3 setup and backup verification)

**Phase 4**: Fix idle-in-transaction sources in code
- **Status**: Not yet implemented
- **Impact**: Prevent future idle-in-transaction issues
- **Effort**: 2-3 days of code review and testing

See the comprehensive analysis in [/Users/florianschabus/.claude/plans/lexical-cooking-ullman.md] for details.

---

## Troubleshooting

### "psql: error: could not translate host name"
**Cause**: Railway DATABASE_URL uses internal networking.
**Solution**: Run commands via `railway run bash -c '...'` instead of locally.

### "ERROR: could not obtain lock on relation"
**Cause**: Table is locked by active queries.
**Solution**: Wait for queries to complete, or kill long-running queries first.

### "VACUUM is already in progress"
**Cause**: Autovacuum is running.
**Solution**: Wait for autovacuum to finish, or cancel it:
```sql
SELECT pg_cancel_backend(pid)
FROM pg_stat_activity
WHERE query LIKE '%autovacuum%';
```

### "Index not found"
**Cause**: Index was already dropped or never existed.
**Solution**: This is expected if running Phase 2 multiple times. Check output for confirmation.

---

## Support

For questions or issues:
1. Check the comprehensive analysis: [/Users/florianschabus/.claude/plans/lexical-cooking-ullman.md]
2. Run health check: `railway run bash -c 'psql "$DATABASE_URL" -f scripts/maintenance/verify_database_health.sql'`
3. Check Railway logs: `railway logs --follow`
