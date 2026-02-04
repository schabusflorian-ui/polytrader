#!/bin/bash

# Quick Deployment Script for Polytrader
# Starts API server and trading loop

# Navigate to project root (relative to script location)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT" || exit 1

# Activate virtual environment if it exists
if [ -f .venv/bin/activate ]; then
    source .venv/bin/activate
elif [ -f venv/bin/activate ]; then
    source venv/bin/activate
fi

# Create logs directory if it doesn't exist
mkdir -p logs

echo "🚀 Starting Polytrader Services"
echo "==============================="
echo ""

# Check if services are already running
if [ -f .api.pid ] && kill -0 $(cat .api.pid) 2>/dev/null; then
    echo "⚠️  API server already running (PID: $(cat .api.pid))"
    echo "   Stop it with: kill $(cat .api.pid)"
    exit 1
fi

if [ -f .trading.pid ] && kill -0 $(cat .trading.pid) 2>/dev/null; then
    echo "⚠️  Trading loop already running (PID: $(cat .trading.pid))"
    echo "   Stop it with: kill $(cat .trading.pid)"
    exit 1
fi

# Start API server
echo "📡 Starting API server on port 8000..."
nohup uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --workers 1 > logs/api.log 2>&1 &
API_PID=$!
echo $API_PID > .api.pid

# Wait for API to start
sleep 5

# Check if API is responding
if curl -s http://localhost:8000/health/ | grep -q "healthy\|database"; then
    echo "✅ API server started successfully (PID: $API_PID)"
    echo "   URL: http://localhost:8000"
    echo "   Logs: tail -f logs/api.log"
else
    echo "❌ API server failed to start"
    echo "   Check logs: cat logs/api.log"
    kill $API_PID 2>/dev/null || true
    exit 1
fi

echo ""

# Start trading loop
echo "🔄 Starting trading loop..."
nohup python -m polytrader.orchestration.trading_loop > logs/trading.log 2>&1 &
TRADING_PID=$!
echo $TRADING_PID > .trading.pid

sleep 2

echo "✅ Trading loop started (PID: $TRADING_PID)"
echo "   Logs: tail -f logs/trading.log"

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ Polytrader Deployed Successfully!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📍 Service URLs:"
echo "   API Server:  http://localhost:8000"
echo "   Health:      http://localhost:8000/health/"
echo "   Metrics:     http://localhost:8000/api/metrics"
echo "   API Docs:    http://localhost:8000/docs"
echo ""
echo "📝 Process IDs:"
echo "   API Server:   $API_PID"
echo "   Trading Loop: $TRADING_PID"
echo ""
echo "📋 Useful Commands:"
echo "   View logs:       tail -f logs/api.log logs/trading.log"
echo "   Check health:    curl http://localhost:8000/health/"
echo "   View metrics:    curl http://localhost:8000/api/metrics"
echo "   Stop services:   kill \$(cat .api.pid .trading.pid)"
echo ""
echo "🎉 System is now running!"
