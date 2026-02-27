# How to Run Migration 085 in Railway

## Problem
The `railway run` command executes locally and cannot reach Railway's internal PostgreSQL host (`postgres.railway.internal`). We need to run the migration directly in Railway's web console.

## Solution: Run SQL in Railway Dashboard

### Step-by-Step Instructions

1. **Open Railway Dashboard**
   - Go to: https://railway.app/
   - Log in to your account

2. **Navigate to Your Database**
   - Select project: **sublime-learning**
   - Select environment: **production**
   - Click on your **PostgreSQL** service

3. **Open Query Console**
   - Click the **"Data"** tab
   - Click the **"Query"** button (top right)

4. **Run the Migration**
   - Open the file: `RUN_THIS_IN_RAILWAY_CONSOLE.sql`
   - Copy ALL the SQL (Cmd+A, Cmd+C)
   - Paste into Railway's query editor
   - Click **"Execute"** or press **Cmd+Enter**

5. **Verify Success**
   - You should see: `✅ Migration 085 applied successfully!`
   - No errors should appear

## What This Migration Does

Adds 4 columns to the `kill_switch_state` table:
- `signal_generation_stopped` - Tracks if signal generation was stopped
- `pending_orders_cancelled` - Tracks if pending orders were cancelled
- `positions_closed` - Tracks if positions were closed
- `should_close_positions` - User preference for closing positions

## After Migration: Validate Deployment

Once the migration succeeds, run these commands locally:

### Quick Validation (30 seconds)
```bash
bash scripts/quick_prod_check.sh
```

### Full Validation (2 minutes)
```bash
railway run bash scripts/validate_phase1_production.sh
```

### Start Monitoring (continuous)
```bash
railway run python3 scripts/monitor_phase1_production.py --interval 60
```

## Alternative: Run via Railway Service

If you have a Railway service deployed (not just local CLI), you can run:

```bash
# In Railway service's shell or as a one-off task
python3 deployment/railway/run-migrations.py
```

This will run ALL pending migrations, including 085.

## Troubleshooting

### Error: "relation kill_switch_state does not exist"
The `kill_switch_state` table doesn't exist. You need to run earlier migrations first.

**Solution**: Run all migrations:
```sql
-- In Railway query console
\i deployment/railway/run-migrations.py
```

### Error: "column already exists"
The migration was already applied (this is fine - the migration is idempotent).

**Solution**: No action needed. Proceed to validation.

### Error: "table _migrations does not exist"
The migration tracking table is missing.

**Solution**: Create it first:
```sql
CREATE TABLE IF NOT EXISTS _migrations (
    id SERIAL PRIMARY KEY,
    filename VARCHAR(255) NOT NULL UNIQUE,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'applied'
);
```

Then run the migration again.

## What's Next?

After successful migration:
1. ✅ Validate Phase 1 deployment
2. ✅ Monitor for 24 hours
3. ✅ Check for any issues
4. ✅ Proceed to Phase 2 if all checks pass

## Need Help?

If you encounter issues:
1. Check Railway service logs
2. Verify DATABASE_URL is correct
3. Ensure PostgreSQL service is running
4. Check that you have write permissions to the database
