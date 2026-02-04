#!/bin/bash
# Integration Monitoring Dashboard
# Monitors logs for IC filtering, orderbook enhancement, and factor enrichment

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
echo "=========================================="
echo "   POLYTRADER INTEGRATION MONITOR"
echo "=========================================="
echo ""
echo "Monitoring for:"
echo "  ✓ IC Filtering (strategy_filtered_by_ic, strategy_passed_ic_filter)"
echo "  ✓ Orderbook Enhancement (signal_enhanced_with_orderbook)"
echo "  ✓ Factor Enrichment (context_enriched_with_factors)"
echo ""
echo "Press Ctrl+C to stop"
echo "=========================================="
echo ""

# Create a temp file to track counts
TEMP_FILE=$(mktemp)
echo "0 0 0" > $TEMP_FILE

# Function to update counts
update_counts() {
    IC_COUNT=$(grep -r "strategy_filtered_by_ic\|strategy_passed_ic_filter" logs/*.log 2>/dev/null | wc -l | tr -d ' ')
    OB_COUNT=$(grep -r "signal_enhanced_with_orderbook" logs/*.log 2>/dev/null | wc -l | tr -d ' ')
    FACTOR_COUNT=$(grep -r "context_enriched_with_factors" logs/*.log 2>/dev/null | wc -l | tr -d ' ')
    
    echo "📊 Integration Events (Total):"
    echo "   IC Filtering:       $IC_COUNT events"
    echo "   Orderbook Enhancement: $OB_COUNT events"
    echo "   Factor Enrichment:  $FACTOR_COUNT events"
    echo ""
}

# Show initial counts
update_counts

# Monitor all logs in real-time
echo "🔍 Live Event Stream:"
echo "---"
tail -f logs/*.log 2>/dev/null | grep --line-buffered -E "strategy_filtered_by_ic|strategy_passed_ic_filter|signal_enhanced_with_orderbook|context_enriched_with_factors|edge_estimated|ic_calculator" | while read line; do
    # Color code different event types
    if echo "$line" | grep -q "strategy_filtered_by_ic"; then
        echo "🔴 [IC FILTER] $line"
    elif echo "$line" | grep -q "strategy_passed_ic_filter"; then
        echo "🟢 [IC PASS]   $line"
    elif echo "$line" | grep -q "signal_enhanced_with_orderbook"; then
        echo "📖 [ORDERBOOK] $line"
    elif echo "$line" | grep -q "context_enriched_with_factors"; then
        echo "📊 [FACTORS]   $line"
    elif echo "$line" | grep -q "edge_estimated"; then
        echo "💰 [EDGE]      $line"
    else
        echo "ℹ️  [INFO]      $line"
    fi
    echo ""
done

rm -f $TEMP_FILE
