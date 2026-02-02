#!/bin/bash
# Start the Polytrader API server

cd "$(dirname "$0")"

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    source .venv/bin/activate
fi

# Start the API server
echo "Starting Polytrader API server..."
echo "API will be available at http://localhost:8000"
echo "API docs will be available at http://localhost:8000/docs"
echo ""
echo "Press Ctrl+C to stop the server"
echo ""

python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
