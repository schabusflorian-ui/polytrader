# Fixing launchctl Bootstrap Error for PostgreSQL

## The Problem

When running `brew services start postgresql@14`, you may see:
```
Bootstrap failed: 5: Input/output error
Error: Failure while executing; `/bin/launchctl bootstrap gui/501 ...` exited with 5.
```

This is a common macOS issue with launchctl.

## Solution 1: Start PostgreSQL Manually (Recommended)

Use the manual start script that bypasses launchctl:

```bash
# Run the manual start script
./scripts/start_postgresql_manual.sh
```

This script:
- Finds PostgreSQL installation automatically
- Starts PostgreSQL using `pg_ctl` directly
- Bypasses launchctl entirely
- Verifies PostgreSQL is running

## Solution 2: Fix launchctl Issue

### Step 1: Unload the broken service

```bash
# Unload the service
launchctl unload ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist

# Or remove it completely
rm ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist
```

### Step 2: Start PostgreSQL manually

```bash
# Add PostgreSQL to PATH
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"

# Start PostgreSQL
pg_ctl -D /opt/homebrew/var/postgresql@14 -l /opt/homebrew/var/log/postgresql@14.log start
```

### Step 3: Verify it's running

```bash
pg_isready -h localhost -p 5432
```

## Solution 3: Use Postgres.app (Easiest)

If you continue having issues with Homebrew services:

1. Download Postgres.app: https://postgresapp.com/
2. Install and launch the app
3. Click "Initialize" to create a server
4. Update your `.env` file:
   ```
   DATABASE_URL=postgresql://localhost:5432/polytrader
   ```

## Solution 4: Add PostgreSQL to PATH Permanently

To avoid PATH issues, add PostgreSQL to your shell profile:

```bash
# Add to ~/.zshrc (or ~/.bash_profile)
echo 'export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"' >> ~/.zshrc

# Reload shell
source ~/.zshrc

# Verify
which pg_ctl
which psql
```

## After PostgreSQL is Running

Once PostgreSQL starts successfully:

1. **Verify connection**:
   ```bash
   python scripts/check_postgresql_health.py
   ```

2. **Run data exploration**:
   ```bash
   python scripts/explore_data.py structure
   ```

3. **Setup database** (if not done):
   ```bash
   ./scripts/setup_postgresql.sh
   ```

## Troubleshooting

### "pg_ctl: command not found"

**Solution**: Add PostgreSQL to PATH:
```bash
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"
```

### "Port 5432 already in use"

**Solution**: Check what's using the port:
```bash
lsof -i :5432
```

Kill the process or use a different port.

### "Permission denied" on data directory

**Solution**: Fix permissions:
```bash
chmod 700 /opt/homebrew/var/postgresql@14
```

### PostgreSQL starts but immediately stops

**Solution**: Check the log file:
```bash
tail -f /opt/homebrew/var/log/postgresql@14.log
```

Common causes:
- Corrupted data directory
- Wrong permissions
- Port conflict

## Quick Reference

```bash
# Start PostgreSQL manually
./scripts/start_postgresql_manual.sh

# Check if running
pg_isready -h localhost -p 5432

# Stop PostgreSQL
pg_ctl -D /opt/homebrew/var/postgresql@14 stop

# View logs
tail -f /opt/homebrew/var/log/postgresql@14.log

# Connect to database
psql -h localhost -d polytrader
```
