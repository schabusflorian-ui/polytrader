# Factor Analysis Runbook

**Purpose**: Operational guide for running and monitoring the Factor Analysis system  
**Audience**: DevOps, SRE, Production Engineers  
**Last Updated**: 2026-01-21

---

## Services Overview

### 1. FactorCalculationService
**Purpose**: Calculates market factors on tiered schedule  
**Script**: `scripts/start_factor_calculation_service.py`  
**Schedule**: 
- Tier 1: Top 100 markets every 15 minutes
- Tier 2: All markets every hour
- Tier 3: Category aggregates hourly

### 2. WhaleTrackingService
**Purpose**: Collects whale data and populates factor tables  
**Script**: `scripts/start_whale_tracking.py`  
**Schedule**:
- Whale positions: Every 6 hours
- Flow metrics: Every 5 minutes
- Market success: Every hour
- Trader performance: Daily at midnight

---

## Starting Services

### Start FactorCalculationService
```bash
cd /Users/florianschabus/polytrader
source .venv/bin/activate

# With default settings
nohup python scripts/start_factor_calculation_service.py > logs/factor_service.log 2>&1 &

# With custom intervals
FACTOR_TIER1_INTERVAL=10 \
FACTOR_TIER2_INTERVAL=30 \
FACTOR_TIER1_COUNT=200 \
nohup python scripts/start_factor_calculation_service.py > logs/factor_service.log 2>&1 &
```

### Start WhaleTrackingService
```bash
# Requires whale addresses configured in config/whale_addresses.txt
nohup python scripts/start_whale_tracking.py > logs/whale_tracking.log 2>&1 &
```

---

## Stopping Services

```bash
# Stop FactorCalculationService
pkill -f start_factor_calculation_service

# Stop WhaleTrackingService
pkill -f start_whale_tracking

# Verify stopped
ps aux | grep -E "factor_calculation|whale_tracking" | grep -v grep
```

---

## Health Checks

### Automated Health Check
```bash
# Run comprehensive health check
./scripts/monitor_factor_health.sh

# Expected output:
# ✅ FactorCalculationService: RUNNING
# ✅ WhaleTrackingService: RUNNING
# ✅ Factor data freshness: OK
# ✅ Trader profile freshness: OK
```

### Manual Checks

**Check if services are running**:
```bash
ps aux | grep -E "factor_calculation|whale_tracking" | grep -v grep
```

**Check factor data freshness**:
```bash
psql -d polytrader -c "
SELECT 
    COUNT(*) as total,
    MAX(created_at) as most_recent,
    EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/3600 as hours_old
FROM market_factor_scores;
"
```

**Check whale data freshness**:
```bash
psql -d polytrader -c "
SELECT 
    COUNT(*) as total,
    MAX(api_last_updated) as most_recent,
    EXTRACT(EPOCH FROM (NOW() - MAX(api_last_updated)))/3600 as hours_old
FROM trader_profiles;
"
```

---

## Monitoring

### Log Locations
- FactorCalculationService: `logs/factor_service.log`
- WhaleTrackingService: `logs/whale_tracking.log`
- Main application: `logs/polytrader.log`

### Key Log Patterns

**Factor calculations**:
```bash
tail -f logs/factor_service.log | grep "tier.*_calculation_completed"
```

**Whale tracking**:
```bash
tail -f logs/whale_tracking.log | grep "whale_tracking_stats"
```

**Flow metrics**:
```bash
tail -f logs/polytrader.log | grep "flow_metrics_calculation_complete"
```

**Errors**:
```bash
tail -f logs/*.log | grep -i "error\|failed"
```

### Performance Metrics

**Factor calculation performance**:
```bash
# Recent calculation durations
psql -d polytrader -c "
SELECT 
    score_date,
    universe_size,
    calculation_version
FROM market_factor_scores
WHERE created_at > NOW() - INTERVAL '24 hours'
ORDER BY created_at DESC
LIMIT 20;
"
```

**Top markets by composite score**:
```bash
psql -d polytrader -c "
SELECT 
    m.question,
    mfs.composite_score,
    mfs.smart_money_factor,
    mfs.whale_activity_factor
FROM market_factor_scores mfs
JOIN markets m ON mfs.market_id = m.id
WHERE mfs.created_at > NOW() - INTERVAL '1 hour'
ORDER BY mfs.composite_score DESC NULLS LAST
LIMIT 10;
"
```

---

## Alerts

### Critical Alerts (Immediate Action)

**Service Down**:
```bash
if ! pgrep -f "factor_calculation_service" > /dev/null; then
    echo "CRITICAL: FactorCalculationService is down!"
    # Restart service
    nohup python scripts/start_factor_calculation_service.py > logs/factor_service.log 2>&1 &
fi
```

**Data Staleness (>6 hours)**:
```bash
# Check factor data age
HOURS_OLD=$(psql -d polytrader -t -c "
SELECT EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/3600 
FROM market_factor_scores;" | tr -d ' ')

if (( $(echo "$HOURS_OLD > 6" | bc -l) )); then
    echo "CRITICAL: Factor data is ${HOURS_OLD}h old!"
    # Check service status and restart if needed
fi
```

### Warning Alerts (Monitor)

**High None Rate (>50% for Phase 2 factors)**:
```bash
psql -d polytrader -c "
SELECT 
    COUNT(*) FILTER (WHERE smart_money_factor IS NULL) * 100.0 / COUNT(*) as none_pct
FROM market_factor_scores
WHERE created_at > NOW() - INTERVAL '1 hour';
"
```

**Low Trader Coverage (<100 profiles)**:
```bash
COUNT=$(psql -d polytrader -t -c "SELECT COUNT(*) FROM trader_profiles;" | tr -d ' ')
if [ "$COUNT" -lt 100 ]; then
    echo "WARNING: Only $COUNT trader profiles (need 100+)"
fi
```

---

## Troubleshooting

### Problem: FactorCalculationService keeps crashing

**Check logs**:
```bash
tail -100 logs/factor_service.log | grep -i error
```

**Common causes**:
1. Database connection issues → Check PostgreSQL is running
2. Out of memory → Check available RAM, reduce tier1_count
3. Calculation errors → Check for bad data in market_metrics

**Solution**:
```bash
# Restart with more conservative settings
FACTOR_TIER1_COUNT=50 \
FACTOR_TIER1_INTERVAL=30 \
python scripts/start_factor_calculation_service.py
```

### Problem: All Phase 2 factors return None

**Check whale data**:
```bash
psql -d polytrader -c "SELECT COUNT(*) FROM trader_profiles;"
psql -d polytrader -c "SELECT COUNT(*) FROM trader_market_activity;"
psql -d polytrader -c "SELECT COUNT(*) FROM market_flow_metrics;"
```

**If counts are 0**: Whale tracking not running or no whale addresses configured

**Solution**:
1. Configure whale addresses: `echo "0xADDRESS" >> config/whale_addresses.txt`
2. Start whale tracking: `python scripts/start_whale_tracking.py`
3. Wait 6 hours for first collection

### Problem: Flow metrics not updating

**Check OHLCV data**:
```bash
psql -d polytrader -c "
SELECT COUNT(*) 
FROM ohlcv_bars 
WHERE timestamp > NOW() - INTERVAL '1 hour';
"
```

**If 0**: OHLCV collection not running

**Solution**:
Start data collection services (check other runbooks)

---

## Scaling

### Horizontal Scaling

Run FactorCalculationService on separate instance:

```bash
# On dedicated factor calculation server
export DATABASE_URL="postgresql://user:pass@db-host:5432/polytrader"
python scripts/start_factor_calculation_service.py
```

### Vertical Scaling

Increase tier 1 market count for more coverage:

```bash
# Calculate top 500 markets every 15 minutes
FACTOR_TIER1_COUNT=500 python scripts/start_factor_calculation_service.py
```

### Performance Tuning

**If calculations are slow**:
- Reduce tier1_count (process fewer markets)
- Increase tier1_interval (calculate less frequently)
- Disable Phase 2/3 factors temporarily

**If database load is high**:
- Add database read replicas
- Cache factor scores in Redis
- Increase calculation intervals

---

## Deployment Checklist

### Initial Deployment

- [ ] PostgreSQL running and accessible
- [ ] Database migrations applied (016, 017)
- [ ] Dependencies installed (greenlet, asyncpg)
- [ ] Whale addresses configured (config/whale_addresses.txt)
- [ ] Logs directory exists
- [ ] Start FactorCalculationService
- [ ] Start WhaleTrackingService
- [ ] Run health check script
- [ ] Monitor for 1 hour
- [ ] Verify data populating

### Production Deployment

- [ ] Test in staging environment first
- [ ] Set up log rotation
- [ ] Configure alerting (PagerDuty, Slack, etc.)
- [ ] Set up monitoring dashboards
- [ ] Document rollback procedure
- [ ] Have backup whale addresses
- [ ] Test failover scenarios

---

## Rollback Procedure

### If FactorCalculationService causes issues

```bash
# 1. Stop the service
pkill -f start_factor_calculation_service

# 2. Disable factor filtering in trading (if needed)
export USE_FACTOR_ANALYSIS=false

# 3. Restart trading services
systemctl restart polytrader-api

# 4. Verify trading continues normally
tail -f logs/polytrader.log | grep "trade_planned"
```

### If whale tracking causes issues

```bash
# 1. Stop whale tracking
pkill -f start_whale_tracking

# 2. Factor calculations will continue with basic factors only
# 3. Phase 2/3 factors will return None (graceful degradation)
```

---

## Performance Benchmarks

### Expected Performance

| Metric | Target | Acceptable | Alert Threshold |
|--------|--------|------------|-----------------|
| Calculation duration (single market) | <100ms | <500ms | >1s |
| Tier 1 completion time | <5min | <10min | >15min |
| Tier 2 completion time | <30min | <60min | >90min |
| Factor data freshness | <1h | <4h | >6h |
| Whale data freshness | <6h | <12h | >24h |
| Phase 2 factor availability | >50% | >30% | <20% |

### Actual Performance (Measure After 24h)

```bash
# Record actual metrics here after deployment
# ...
```

---

## Contact & Escalation

**On-call Engineer**: [Configure in production]  
**Escalation Path**: [Configure in production]  
**Documentation**: This runbook + FACTOR_ANALYSIS_ARCHITECTURE_DECISIONS.md

---

**Version**: 1.0  
**Last Updated**: 2026-01-21  
**Maintained By**: AI Agent (Factor Analysis Team)
