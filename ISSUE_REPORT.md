# PostgreSQL Startup Issue - Quick Reference

## The Problem

**Error**: `Bootstrap failed: 5: Input/output error` when running `brew services start postgresql@14`

**System**: macOS 12.7.4 (Monterey)  
**PostgreSQL**: postgresql@14 via Homebrew  
**Location**: `/opt/homebrew/opt/postgresql@14`

## Quick Fix (Works Now)

```bash
# Start PostgreSQL manually (bypasses launchctl)
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"
pg_ctl -D /opt/homebrew/var/postgresql@14 -l /opt/homebrew/var/log/postgresql@14.log start

# Verify
pg_isready -h localhost -p 5432
```

## What's Wrong

The macOS `launchctl` service manager is failing to bootstrap the PostgreSQL service. This is a known macOS/Homebrew issue, not a PostgreSQL problem.

## Solutions to Try

1. **Manual start** (works immediately) - see above
2. **Fix LaunchAgent**: `launchctl unload ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist && rm ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist && brew services start postgresql@14`
3. **Reinstall service**: `brew services stop postgresql@14 && brew uninstall postgresql@14 && brew install postgresql@14 && brew services start postgresql@14`
4. **Use Postgres.app**: Download from https://postgresapp.com/ (GUI alternative)

## Full Details

See `docs/POSTGRESQL_ISSUE_DESCRIPTION.md` for complete troubleshooting guide.
