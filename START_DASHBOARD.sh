#!/bin/bash
# Start Polytrader Real-Time Dashboard
# Usage: ./START_DASHBOARD.sh

cd "$(dirname "$0")"

echo "🚀 Starting Polytrader Dashboard..."
echo ""
echo "📊 Dashboard Features:"
echo "   - Real-time system metrics"
echo "   - Agent performance monitoring"
echo "   - Whale tracker analytics"
echo "   - OHLCV data visualization"
echo "   - System health status"
echo ""
echo "🌐 Dashboard will open at: http://localhost:8501"
echo ""
echo "Press Ctrl+C to stop the dashboard"
echo ""

# Start streamlit
/Users/florianschabus/Library/Python/3.9/bin/streamlit run dashboard/app.py
