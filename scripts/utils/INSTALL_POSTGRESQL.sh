#!/bin/bash
# Quick PostgreSQL Installation Helper for macOS

echo "=== PostgreSQL Installation Helper ==="
echo ""
echo "This script will help you install PostgreSQL on macOS."
echo ""

# Check if Homebrew is installed
if ! command -v brew &> /dev/null; then
    echo "Homebrew is not installed."
    echo "Install Homebrew first: https://brew.sh"
    echo "Then run: brew install postgresql@14"
    exit 1
fi

echo "Installing PostgreSQL 14..."
brew install postgresql@14

echo ""
echo "Starting PostgreSQL service..."
brew services start postgresql@14

echo ""
echo "Waiting for PostgreSQL to start..."
sleep 3

# Check if it's running
if pg_isready &> /dev/null; then
    echo "✓ PostgreSQL is running!"
    echo ""
    echo "Next steps:"
    echo "  1. Run: ./scripts/setup_postgresql.sh"
    echo "  2. Run: python scripts/check_postgresql_health.py"
else
    echo "⚠ PostgreSQL may not be fully started yet."
    echo "  Try: brew services restart postgresql@14"
    echo "  Then run: ./scripts/setup_postgresql.sh"
fi
