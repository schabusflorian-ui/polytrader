# PostgreSQL Installation Guide

## macOS Installation

### Option 1: Homebrew (Recommended)

```bash
# Install PostgreSQL 14
brew install postgresql@14

# Start PostgreSQL service
brew services start postgresql@14

# Verify installation
psql --version
pg_isready
```

### Option 2: Postgres.app (GUI)

1. Download from: https://postgresapp.com/
2. Install and launch the app
3. Click "Initialize" to create a new server
4. The app will add PostgreSQL to your PATH

### Option 3: Official Installer

1. Download from: https://www.postgresql.org/download/macosx/
2. Run the installer
3. Follow the installation wizard
4. Note the installation path (usually `/Library/PostgreSQL/14/`)

## Linux Installation (Ubuntu/Debian)

```bash
# Update package list
sudo apt-get update

# Install PostgreSQL 14
sudo apt-get install postgresql-14 postgresql-contrib-14

# Start PostgreSQL service
sudo systemctl start postgresql
sudo systemctl enable postgresql

# Verify installation
psql --version
sudo systemctl status postgresql
```

## Verify Installation

After installation, verify PostgreSQL is working:

```bash
# Check if PostgreSQL is running
pg_isready

# Check version
psql --version

# Try connecting (default user is your system user)
psql postgres
```

## Install TimescaleDB (Optional but Recommended)

### macOS (Homebrew)

```bash
brew install timescaledb
```

### Linux (Ubuntu/Debian)

```bash
# Add TimescaleDB repository
sudo sh -c "echo 'deb https://packagecloud.io/timescale/timescaledb/ubuntu/ $(lsb_release -c -s) main' > /etc/apt/sources.list.d/timescaledb.list"
wget --quiet -O - https://packagecloud.io/timescale/timescaledb/gpgkey | sudo apt-key add -
sudo apt-get update

# Install TimescaleDB
sudo apt-get install timescaledb-2-postgresql-14

# Tune TimescaleDB
sudo timescaledb-tune
```

## After Installation

Once PostgreSQL is installed, run the setup script:

```bash
./scripts/setup_postgresql.sh
```

This will:
1. Create the `polytrader` database
2. Create a `polytrader` user
3. Install TimescaleDB extension
4. Run all migrations
5. Update your `.env` file

## Troubleshooting

### PostgreSQL not in PATH

If `psql` command is not found:

**macOS (Homebrew):**
```bash
# Add to your ~/.zshrc or ~/.bash_profile
export PATH="/usr/local/opt/postgresql@14/bin:$PATH"
# or
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"
```

**macOS (Official Installer):**
```bash
# Add to your ~/.zshrc or ~/.bash_profile
export PATH="/Library/PostgreSQL/14/bin:$PATH"
```

Then reload your shell:
```bash
source ~/.zshrc  # or source ~/.bash_profile
```

### Connection Issues

If you get "connection refused":

1. **Check if PostgreSQL is running:**
   ```bash
   pg_isready
   ```

2. **Start PostgreSQL:**
   ```bash
   # macOS (Homebrew)
   brew services start postgresql@14
   
   # Linux
   sudo systemctl start postgresql
   ```

3. **Check PostgreSQL port:**
   ```bash
   # Default is 5432
   lsof -i :5432
   ```

### Permission Issues

If you get permission errors:

```bash
# macOS: Create a postgres superuser (if needed)
createuser -s postgres

# Linux: Switch to postgres user
sudo -u postgres psql
```

## Next Steps

After PostgreSQL is installed and running:

1. Run setup: `./scripts/setup_postgresql.sh`
2. Verify health: `python scripts/check_postgresql_health.py`
3. Run tests: `python scripts/test_production.py`
