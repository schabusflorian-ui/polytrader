#!/bin/bash
# Quick database data check

DB_URL="${DATABASE_URL:-postgresql://localhost:5432/polytrader}"

echo "================================"
echo "DATA AVAILABILITY CHECK"
echo "================================"

psql $DB_URL -c "
SELECT 
  'Markets' as metric, COUNT(*)::text as value 
FROM markets
UNION ALL
SELECT 'Markets with OHLCV', COUNT(DISTINCT market_id)::text FROM ohlcv_bars
UNION ALL
SELECT 'Total OHLCV Bars', COUNT(*)::text FROM ohlcv_bars
UNION ALL
SELECT 'Markets Ready (30+ bars)', COUNT(*)::text FROM (
  SELECT market_id FROM ohlcv_bars GROUP BY market_id HAVING COUNT(*) >= 30
) t
UNION ALL
SELECT 'Total Trades', COUNT(*)::text FROM trades;
"

echo ""
echo "================================"
echo "DATA TIMESPAN"
echo "================================"

psql $DB_URL -c "
SELECT 
  TO_CHAR(MIN(timestamp), 'YYYY-MM-DD HH24:MI') as oldest_data, 
  TO_CHAR(MAX(timestamp), 'YYYY-MM-DD HH24:MI') as newest_data,
  ROUND(EXTRACT(EPOCH FROM (MAX(timestamp) - MIN(timestamp)))/3600, 1) || ' hours' as history_span,
  ROUND(EXTRACT(EPOCH FROM (MAX(timestamp) - MIN(timestamp)))/86400, 1) || ' days' as history_days
FROM ohlcv_bars;
"
