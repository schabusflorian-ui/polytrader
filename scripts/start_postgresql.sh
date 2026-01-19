#!/bin/bash
# Start PostgreSQL manually (if service fails)

set -e

export PATH="/opt/homebrew/bin:$PATH"

echo "=== Starting PostgreSQL ==="

# Try to find data directory
DATA_DIR=""
if [ -d "/opt/homebrew/var/postgresql@14" ]; then
    DATA_DIR="/opt/homebrew/var/postgresql@14"
elif [ -d "/opt/homebrew/var/postgres" ]; then
    DATA_DIR="/opt/homebrew/var/postgres"
elif [ -d "$HOME/Library/Application Support/Postgres/var-14" ]; then
    DATA_DIR="$HOME/Library/Application Support/Postgres/var-14"
else
    echo "PostgreSQL data directory not found."
    echo "Initializing new database..."
    DATA_DIR="/opt/homebrew/var/postgresql@14"
    mkdir -p "$DATA_DIR"
    initdb -D "$DATA_DIR" --locale=C --encoding=UTF8
fi

echo "Using data directory: $DATA_DIR"

# Start PostgreSQL
LOG_FILE="/opt/homebrew/var/log/postgresql@14.log"
mkdir -p "$(dirname "$LOG_FILE")"

echo "Starting PostgreSQL..."
pg_ctl -D "$DATA_DIR" -l "$LOG_FILE" start

echo "Waiting for PostgreSQL to start..."
sleep 3

# Check if it's running
if pg_isready; then
    echo "✓ PostgreSQL is running!"
    echo ""
    echo "You can now run:"
    echo "  ./scripts/setup_postgresql.sh"
else
    echo "✗ PostgreSQL failed to start"
    echo "Check log: $LOG_FILE"
    exit 1
fi
