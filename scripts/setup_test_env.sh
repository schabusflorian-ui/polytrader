#!/bin/bash
# Setup script for testing environment

set -e

echo "Setting up polytrader test environment..."

# Create virtual environment if it doesn't exist
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

# Activate virtual environment
source .venv/bin/activate

# Upgrade pip
pip install --upgrade pip

# Install dependencies
echo "Installing dependencies..."
pip install -e ".[dev]"

echo "Setup complete! Activate the environment with: source .venv/bin/activate"
echo "Run tests with: pytest"
