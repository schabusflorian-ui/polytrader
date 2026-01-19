# Starting PostgreSQL for Data Exploration

## Quick Start

### Option 1: Using Homebrew Services (macOS - Recommended)

```bash
# Check if PostgreSQL is installed
brew list | grep postgresql

# Start PostgreSQL service
brew services start postgresql@14
# or if you have a different version:
brew services start postgresql

# Verify it's running
brew services list | grep postgresql
```

### Option 2: Using the Project Script

```bash
# Make script executable (if needed)
chmod +x scripts/start_postgresql.sh

# Run the start script
./scripts/start_postgresql.sh
```

### Option 3: Manual Start (if service fails)

```bash
# Find PostgreSQL installation
which pg_ctl
which postgres

# Start manually (adjust paths as needed)
pg_ctl -D /opt/homebrew/var/postgresql@14 -l /opt/homebrew/var/log/postgresql.log start

# Or for Postgres.app users
open -a Postgres
```

## Verify PostgreSQL is Running

### Method 1: Using the Health Check Script

```bash
source .venv/bin/activate
python scripts/check_postgresql_health.py
```

You should see:
```
✓ Connected to PostgreSQL
  Version: PostgreSQL 14.x
```

### Method 2: Direct Connection Test

```bash
# Test connection
pg_isready -h localhost -p 5432

# Or connect directly
psql -h localhost -U user -d polytrader -c "SELECT version();"
```

## Common Issues and Solutions

### Issue 1: "Operation not permitted"

**Cause**: PostgreSQL server is not running or firewall blocking connection.

**Solution**:
```bash
# Start PostgreSQL
brew services start postgresql@14

# Or check if it's already running
pg_isready
```

### Issue 2: "Connection refused"

**Cause**: PostgreSQL is not listening on the expected port.

**Solution**:
```bash
# Check what's running on port 5432
lsof -i :5432

# Check PostgreSQL configuration
psql -h localhost -p 5432 -U postgres -c "SHOW port;"
```

### Issue 3: "Database does not exist"

**Cause**: The `polytrader` database hasn't been created yet.

**Solution**:
```bash
# Run the setup script
./scripts/setup_postgresql.sh

# Or create manually
createdb polytrader
```

### Issue 4: "Authentication failed"

**Cause**: Wrong username/password in `.env` file.

**Solution**:
1. Check your `.env` file:
   ```bash
   grep DATABASE_URL .env
   ```

2. Update with correct credentials:
   ```bash
   DATABASE_URL=postgresql://username:password@localhost:5432/polytrader
   ```

3. Or reset PostgreSQL password:
   ```bash
   psql -U postgres -c "ALTER USER your_user WITH PASSWORD 'new_password';"
   ```

## After PostgreSQL is Running

Once PostgreSQL is started and accessible:

1. **Verify connection**:
   ```bash
   python scripts/check_postgresql_health.py
   ```

2. **Run data exploration**:
   ```bash
   # Market structure analysis
   python scripts/explore_data.py structure
   
   # Full report
   python scripts/explore_data.py full --output report.json
   ```

3. **Check if you have data**:
   ```bash
   psql -h localhost -U user -d polytrader -c "SELECT COUNT(*) FROM markets;"
   ```

## macOS-Specific Notes

### Homebrew Installation Paths

- **Intel Mac**: `/usr/local/opt/postgresql@14/bin`
- **Apple Silicon (M1/M2)**: `/opt/homebrew/opt/postgresql@14/bin`

### Adding to PATH

If `psql` or `pg_ctl` commands are not found:

```bash
# Add to ~/.zshrc or ~/.bash_profile
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"

# Reload shell
source ~/.zshrc
```

### Postgres.app Users

If you're using Postgres.app:

1. Launch the app from Applications
2. Click "Initialize" if it's the first time
3. The app automatically adds PostgreSQL to your PATH
4. Connection string: `postgresql://localhost:5432/polytrader`

## Next Steps

Once PostgreSQL is running:

1. ✅ Verify connection: `python scripts/check_postgresql_health.py`
2. ✅ Run exploration: `python scripts/explore_data.py structure`
3. ✅ Generate report: `python scripts/explore_data.py full --output report.json`

## Troubleshooting Commands

```bash
# Check PostgreSQL status
brew services list | grep postgresql

# View PostgreSQL logs
tail -f /opt/homebrew/var/log/postgresql@14.log

# Check if port 5432 is in use
lsof -i :5432

# Test connection
pg_isready -h localhost -p 5432

# List all databases
psql -h localhost -U postgres -l

# Check active connections
psql -h localhost -U postgres -c "SELECT count(*) FROM pg_stat_activity;"
```
