#!/bin/bash
# Quick status check for backfill processes

echo "=== BACKFILL PROCESS STATUS ==="
echo ""
echo "Running processes:"
ps aux | grep -E "backfill.*\.py" | grep -v grep | awk '{printf "  PID %-6s %s\n", $2, substr($0, index($0,$11))}'
echo ""
echo "Process count: $(ps aux | grep -E 'backfill.*\.py' | grep -v grep | wc -l | tr -d ' ')"
echo ""
echo "Log file: /tmp/backfill_parallel.log"
echo "Monitor with: tail -f /tmp/backfill_parallel.log"
echo ""
