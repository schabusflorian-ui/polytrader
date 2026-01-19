#!/bin/bash
# QUICK REFERENCE - Data Collection Commands
# Copy/paste these commands for common tasks

echo "==============================================="
echo "POLYTRADER DATA COLLECTION - QUICK REFERENCE"
echo "==============================================="
echo ""

echo "📊 CHECK DATABASE STATUS"
echo "------------------------"
echo "psql postgresql://polytrader:password@localhost:5432/polytrader -c \"
SELECT 
    (SELECT COUNT(*) FROM markets) as markets,
    (SELECT COUNT(*) FROM outcomes) as outcomes,
    (SELECT COUNT(*) FROM ohlcv_bars) as bars,
    (SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars) as markets_with_data,
    (SELECT MAX(timestamp) FROM ohlcv_bars) as latest_bar;
\""
echo ""

echo "🔄 ENABLE CONTINUOUS COLLECTION (Every 5 minutes)"
echo "--------------------------------------------------"
echo "crontab -e"
echo "# Add these lines:"
echo "*/5 * * * * /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh"
echo "0 * * * * /Users/florianschabus/polytrader/scripts/discover_new_markets_hourly.sh"
echo ""

echo "📋 VERIFY CRON IS RUNNING"
echo "--------------------------"
echo "crontab -l"
echo ""

echo "📝 WATCH LOGS LIVE"
echo "------------------"
echo "tail -f /Users/florianschabus/polytrader/logs/trades_collection_*.log"
echo ""

echo "🔍 CHECK LAST COLLECTION"
echo "------------------------"
echo "ls -lht /Users/florianschabus/polytrader/logs/ | head -3"
echo "tail -30 /Users/florianschabus/polytrader/logs/trades_collection_*.log | grep 'COMPLETE' -A 10"
echo ""

echo "🧪 TEST MANUAL COLLECTION"
echo "-------------------------"
echo "/Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh"
echo ""

echo "📈 MONITOR DATABASE GROWTH"
echo "--------------------------"
echo "watch -n 60 'psql postgresql://polytrader:password@localhost:5432/polytrader -c \"SELECT COUNT(*) FROM ohlcv_bars;\"'"
echo ""

echo "🏥 CHECK DATABASE HEALTH"
echo "------------------------"
echo "psql postgresql://polytrader:password@localhost:5432/polytrader -c 'SELECT * FROM db_stats;'"
echo "psql postgresql://polytrader:password@localhost:5432/polytrader -c 'SELECT * FROM data_freshness;'"
echo ""

echo "🛑 DISABLE CONTINUOUS COLLECTION"
echo "---------------------------------"
echo "crontab -e"
echo "# Comment out or delete the line with collect_trades_continuous.sh"
echo ""

echo "==============================================="
echo "CURRENT STATUS (as of setup)"
echo "==============================================="
echo "Markets: 2,292"
echo "Outcomes: 2,882"
echo "OHLCV Bars: 2,073"
echo "Markets with Data: 1,254"
echo "==============================================="
echo ""
echo "✅ Ready for continuous collection!"
echo "✅ Run: crontab -e and add the cron line above"
echo ""
