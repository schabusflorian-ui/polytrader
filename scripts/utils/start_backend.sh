#!/bin/bash
# Start the Polytrader backend server

cd "$(dirname "$0")"

echo "Starting Polytrader Backend Server..."
echo ""

# Check if virtual environment exists and activate it
if [ -d ".venv" ]; then
    echo "Activating virtual environment..."
    source .venv/bin/activate
elif [ -d "venv" ]; then
    echo "Activating virtual environment..."
    source venv/bin/activate
fi

# Check if package is installed
if ! python3 -c "import polytrader" 2>/dev/null; then
    echo "⚠️  Package not installed. Installing..."
    echo "Running: pip3 install -e ."
    pip3 install -e .
    if [ $? -ne 0 ]; then
        echo "❌ Installation failed. Please install manually:"
        echo "   pip3 install -e ."
        exit 1
    fi
    echo "✓ Installation complete"
    echo ""
fi

# Check if uvicorn is available
if ! python3 -c "import uvicorn" 2>/dev/null; then
    echo "⚠️  uvicorn not found. Installing..."
    pip3 install uvicorn[standard]
    if [ $? -ne 0 ]; then
        echo "❌ Failed to install uvicorn. Please install manually:"
        echo "   pip3 install uvicorn[standard]"
        exit 1
    fi
fi

echo "Starting server on http://localhost:8000"
echo "API docs: http://localhost:8000/docs"
echo "Health check: http://localhost:8000/health"
echo ""
echo "Press Ctrl+C to stop the server"
echo ""

# Start the server
python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
