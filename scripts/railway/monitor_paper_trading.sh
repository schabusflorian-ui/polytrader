#!/bin/bash
# Monitor Paper Trading on Railway
# Shows live logs from data-collection and trading services

set -e

echo "================================================================"
echo "  Railway Paper Trading Monitor"
echo "  Project: sublime-learning"
echo "================================================================"
echo ""

# Check services available
echo "📋 Available services:"
railway service 2>&1 | head -20
echo ""

# Function to show service logs
show_logs() {
    local service=$1
    local lines=${2:-50}

    echo "================================================================"
    echo "  $service (last $lines lines)"
    echo "================================================================"
    railway logs --service "$service" --tail "$lines" 2>&1 | tail -"$lines"
    echo ""
}

# Monitor mode - follow logs in real-time
if [ "$1" == "--live" ]; then
    echo "🔴 LIVE MODE - Following logs in real-time"
    echo "Press Ctrl+C to stop"
    echo ""

    # Try data-collection first (more likely to have agent activity)
    if railway service | grep -q "data-collection"; then
        echo "Following data-collection service logs..."
        railway logs --service data-collection 2>&1
    else
        echo "data-collection service not found, trying trading..."
        railway logs --service trading 2>&1
    fi
else
    # Snapshot mode - show recent logs from all services
    echo "📊 SNAPSHOT MODE - Recent logs from all services"
    echo ""

    # Check data collection
    if railway service | grep -q "data-collection"; then
        show_logs "data-collection" 100
    fi

    # Check trading loop
    if railway service | grep -q "trading"; then
        show_logs "trading" 100
    fi

    # Check API
    if railway service | grep -q "api"; then
        show_logs "api" 50
    fi

    echo "================================================================"
    echo "✅ Monitor complete"
    echo ""
    echo "Run with --live to follow logs in real-time:"
    echo "  ./scripts/railway/monitor_paper_trading.sh --live"
    echo "================================================================"
fi
