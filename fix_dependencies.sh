#!/bin/bash
# Install missing dependencies

cd "$(dirname "$0")"

echo "Installing missing dependencies..."
echo ""

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
elif [ -d "venv" ]; then
    echo "Activating virtual environment..."
    source venv/bin/activate
fi

# Install cachetools
echo "Installing cachetools..."
pip3 install cachetools>=5.3.0

# Reinstall the package to ensure all dependencies are up to date
echo ""
echo "Reinstalling polytrader package..."
pip3 install -e .

echo ""
echo "✓ Dependencies installed!"
echo ""
echo "Now you can start the backend with:"
echo "  ./start_backend.sh"
echo ""
