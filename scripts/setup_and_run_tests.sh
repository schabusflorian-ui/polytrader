#!/bin/bash
# Setup environment and run production tests

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_DIR"

echo "=========================================="
echo "Polytrader Production Test Setup"
echo "=========================================="

# Check Python version
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
echo "Python version: $PYTHON_VERSION"

# Check if Python 3.11+ is available
if command -v python3.11 &> /dev/null; then
    PYTHON_CMD=python3.11
    echo "Using Python 3.11"
elif command -v python3.12 &> /dev/null; then
    PYTHON_CMD=python3.12
    echo "Using Python 3.12"
else
    PYTHON_CMD=python3
    echo "Using system Python (may need 3.11+)"
fi

# Create virtual environment if it doesn't exist
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    $PYTHON_CMD -m venv .venv
fi

# Activate virtual environment
echo "Activating virtual environment..."
source .venv/bin/activate

# Upgrade pip
echo "Upgrading pip..."
pip install --upgrade pip setuptools wheel --quiet

# Install dependencies
echo "Installing project dependencies..."
pip install -e ".[dev]" --quiet

# Check if .env exists
if [ ! -f ".env" ]; then
    echo "WARNING: .env file not found. Please create it with your API credentials."
    exit 1
fi

echo ""
echo "=========================================="
echo "Running Production Tests"
echo "=========================================="
echo ""

# Run the production test script
python scripts/test_production.py

echo ""
echo "=========================================="
echo "Tests Complete"
echo "=========================================="
