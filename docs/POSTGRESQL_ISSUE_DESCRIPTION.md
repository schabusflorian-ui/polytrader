# PostgreSQL Startup Issue - Problem Description

## Issue Summary

**Problem**: Cannot start PostgreSQL 14 via Homebrew services on macOS  
**Error**: `Bootstrap failed: 5: Input/output error` from launchctl  
**Impact**: PostgreSQL server is not running, blocking database-dependent operations

## Error Details

### Command That Fails
```bash
brew services start postgresql@14
```

### Exact Error Message
```
Bootstrap failed: 5: Input/output error
Try re-running the command as root for richer errors.
Error: Failure while executing; `/bin/launchctl bootstrap gui/501 /Users/florianschabus/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist` exited with 5.
```

### System Information
- **OS**: macOS 12.7.4 (Monterey, Build 21H1123)
- **PostgreSQL Version**: postgresql@14 (via Homebrew)
- **Installation Path**: `/opt/homebrew/opt/postgresql@14`
- **Data Directory**: `/opt/homebrew/var/postgresql@14` (exists and accessible)
- **LaunchAgent File**: `/Users/florianschabus/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist` (exists, appears valid)
- **LaunchAgent Content**: Valid XML plist pointing to `/opt/homebrew/opt/postgresql@14/bin/postgres`

## Root Cause Analysis

### What's Happening

1. **launchctl Bootstrap Failure**: The macOS `launchctl` service manager is failing to bootstrap the PostgreSQL service
2. **Error Code 5**: This typically indicates an I/O error or permission issue
3. **Service Not Starting**: Because launchctl fails, PostgreSQL never actually starts

### Common Causes

1. **Corrupted LaunchAgent File**: The plist file may be corrupted or have invalid permissions
2. **macOS Security Restrictions**: macOS may be blocking launchctl from loading the service
3. **File System Issues**: I/O errors could indicate file system problems
4. **Permission Issues**: The LaunchAgent file or PostgreSQL directories may have wrong permissions
5. **Conflicting Services**: Another PostgreSQL instance or service may be interfering

## Verification Steps

### Check Current Status
```bash
# Check if PostgreSQL is running
pg_isready -h localhost -p 5432

# Check if port 5432 is in use
lsof -i :5432

# Check launchctl status
launchctl list | grep postgresql

# Check LaunchAgent file
ls -la ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist
```

### Check PostgreSQL Installation
```bash
# Verify PostgreSQL is installed
brew list postgresql@14

# Check if binaries exist
ls -la /opt/homebrew/opt/postgresql@14/bin/

# Check data directory
ls -la /opt/homebrew/var/postgresql@14/
```

## Solutions to Try

### Solution 1: Manual Start (Bypass launchctl)

**This is the recommended workaround** - Start PostgreSQL directly without using launchctl:

```bash
# Add PostgreSQL to PATH
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"

# Start PostgreSQL manually
pg_ctl -D /opt/homebrew/var/postgresql@14 -l /opt/homebrew/var/log/postgresql@14.log start

# Verify it's running
pg_isready -h localhost -p 5432
```

**Pros**: Bypasses the launchctl issue entirely  
**Cons**: Doesn't auto-start on boot (need to start manually each time)

### Solution 2: Fix LaunchAgent File

```bash
# Unload the broken service
launchctl unload ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist

# Remove the LaunchAgent file
rm ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist

# Recreate the service
brew services stop postgresql@14
brew services start postgresql@14
```

### Solution 3: Reinstall PostgreSQL Service

```bash
# Stop any running instances
brew services stop postgresql@14

# Remove and reinstall (keeps data)
brew uninstall postgresql@14
brew install postgresql@14

# Try starting again
brew services start postgresql@14
```

### Solution 4: Check and Fix Permissions

```bash
# Fix LaunchAgent permissions
chmod 644 ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist
chown $(whoami) ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist

# Fix PostgreSQL data directory permissions
chmod 700 /opt/homebrew/var/postgresql@14
chown -R $(whoami) /opt/homebrew/var/postgresql@14

# Try starting again
brew services start postgresql@14
```

### Solution 5: Use Postgres.app (Alternative)

If Homebrew services continue to fail:

1. Download Postgres.app: https://postgresapp.com/
2. Install and launch
3. Click "Initialize" to create server
4. Update `.env` file:
   ```
   DATABASE_URL=postgresql://localhost:5432/polytrader
   ```

## Getting Help

### Information to Provide When Asking for Help

1. **Full error message** (already provided above)
2. **macOS version**: `sw_vers`
3. **Homebrew version**: `brew --version`
4. **PostgreSQL version**: `brew info postgresql@14`
5. **Output of verification steps** (see above)
6. **System logs**: `log show --predicate 'process == "launchctl"' --last 1h`

### Where to Get Help

1. **Homebrew Issues**: https://github.com/Homebrew/homebrew-services/issues
2. **PostgreSQL macOS**: https://wiki.postgresql.org/wiki/Homebrew
3. **Stack Overflow**: Tag with `postgresql`, `homebrew`, `macos`, `launchctl`
4. **PostgreSQL Community**: https://www.postgresql.org/community/

### Useful Debug Commands

```bash
# Check system logs for launchctl errors
log show --predicate 'process == "launchctl"' --last 1h | grep -i postgresql

# Check launchctl verbose output
launchctl bootstrap gui/501 ~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist

# Check PostgreSQL log file
tail -f /opt/homebrew/var/log/postgresql@14.log

# Check file system integrity
diskutil verifyVolume /
```

## Current Workaround

Until the issue is resolved, use the manual start method:

```bash
# Create a simple start script
cat > ~/start_postgres.sh << 'EOF'
#!/bin/bash
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"
pg_ctl -D /opt/homebrew/var/postgresql@14 -l /opt/homebrew/var/log/postgresql@14.log start
EOF

chmod +x ~/start_postgres.sh

# Start PostgreSQL
~/start_postgres.sh
```

## Expected Behavior After Fix

Once PostgreSQL starts successfully:

```bash
# Should return: /tmp:5432 - accepting connections
pg_isready -h localhost -p 5432

# Should connect successfully
psql -h localhost -d postgres -c "SELECT version();"

# Health check should pass
python scripts/check_postgresql_health.py
```

## Related Files

- LaunchAgent: `~/Library/LaunchAgents/homebrew.mxcl.postgresql@14.plist`
- Data Directory: `/opt/homebrew/var/postgresql@14`
- Log File: `/opt/homebrew/var/log/postgresql@14.log`
- Binaries: `/opt/homebrew/opt/postgresql@14/bin/`

## Additional Context

This issue is preventing:
- Database health checks
- Data exploration agent from running
- Any database-dependent operations

The manual start workaround allows the system to function, but PostgreSQL won't auto-start on system boot until the launchctl issue is resolved.
