#!/bin/bash
# Start PostgreSQL manually (bypassing launchctl issues)

set -e

echo "=== Starting PostgreSQL Manually ==="

# Add Homebrew PostgreSQL to PATH
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"

# Check if pg_ctl is available
if ! command -v pg_ctl &> /dev/null; then
    echo "✗ pg_ctl not found in PATH"
    echo ""
    echo "Trying to find PostgreSQL installation..."
    
    # Try common locations
    POSSIBLE_PATHS=(
        "/opt/homebrew/opt/postgresql@14/bin"
        "/usr/local/opt/postgresql@14/bin"
        "/Library/PostgreSQL/14/bin"
    )
    
    FOUND=false
    for path in "${POSSIBLE_PATHS[@]}"; do
        if [ -f "$path/pg_ctl" ]; then
            echo "✓ Found PostgreSQL at: $path"
            export PATH="$path:$PATH"
            FOUND=true
            break
        fi
    done
    
    if [ "$FOUND" = false ]; then
        echo "✗ Could not find PostgreSQL installation"
        echo ""
        echo "Please add PostgreSQL to your PATH:"
        echo "  export PATH=\"/opt/homebrew/opt/postgresql@14/bin:\$PATH\""
        echo ""
        echo "Or install PostgreSQL:"
        echo "  brew install postgresql@14"
        exit 1
    fi
fi

# Find data directory
DATA_DIR=""
if [ -d "/opt/homebrew/var/postgresql@14" ]; then
    DATA_DIR="/opt/homebrew/var/postgresql@14"
elif [ -d "/opt/homebrew/var/postgres" ]; then
    DATA_DIR="/opt/homebrew/var/postgres"
elif [ -d "$HOME/Library/Application Support/Postgres/var-14" ]; then
    DATA_DIR="$HOME/Library/Application Support/Postgres/var-14"
else
    echo "✗ PostgreSQL data directory not found"
    echo ""
    echo "Initializing new database..."
    DATA_DIR="/opt/homebrew/var/postgresql@14"
    mkdir -p "$DATA_DIR"
    initdb -D "$DATA_DIR" --locale=C --encoding=UTF8
    echo "✓ Database initialized"
fi

echo "Using data directory: $DATA_DIR"

# Check if already running
if pg_isready -h localhost -p 5432 &> /dev/null; then
    echo "✓ PostgreSQL is already running!"
    exit 0
fi

# Start PostgreSQL
LOG_FILE="/opt/homebrew/var/log/postgresql@14.log"
mkdir -p "$(dirname "$LOG_FILE")"

echo "Starting PostgreSQL..."
pg_ctl -D "$DATA_DIR" -l "$LOG_FILE" start

echo "Waiting for PostgreSQL to start..."
sleep 3

# Check if it's running
if pg_isready -h localhost -p 5432 &> /dev/null; then
    echo "✓ PostgreSQL is running!"
    echo ""
    echo "You can now:"
    echo "  1. Verify connection: python scripts/check_postgresql_health.py"
    echo "  2. Run exploration: python scripts/explore_data.py structure"
    echo "  3. Setup database: ./scripts/setup_postgresql.sh"
else
    echo "✗ PostgreSQL failed to start"
    echo "Check log: $LOG_FILE"
    echo ""
    echo "Common issues:"
    echo "  - Port 5432 already in use: lsof -i :5432"
    echo "  - Permission issues: Check data directory permissions"
    echo "  - Corrupted data: May need to reinitialize"
    exit 1
fi
