# Grafana Dashboard Configuration

## Overview

This document describes the Grafana dashboards for monitoring autonomous trading agents.

## Prerequisites

- Grafana 9.0+ installed
- PostgreSQL data source configured
- TimescaleDB extension enabled (recommended for time-series data)
- Prometheus for metrics (optional but recommended)

## Dashboard Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                  Agent Performance Dashboard                 │
│  • Real-time agent metrics                                  │
│  • Live vs backtest comparison                              │
│  • Position tracking                                        │
│  • Circuit breaker status                                   │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                Tournament Leaderboard Dashboard             │
│  • Agent rankings                                           │
│  • Historical performance                                   │
│  • Capital allocation by tier                               │
│  • Deployment pipeline status                               │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│            System Health & Operations Dashboard             │
│  • Data pipeline health                                     │
│  • API performance                                          │
│  • Database metrics                                         │
│  • Error rates and alerts                                   │
└─────────────────────────────────────────────────────────────┘
```

## Dashboard 1: Agent Performance

### Panels

#### 1.1 Agent Overview (Top Row)

**Metrics:**
- Total Active Agents (stat)
- Live Agents (stat)
- Circuit Breakers Open (stat, red if > 0)
- Total Capital Allocated (stat)

**SQL Query:**
```sql
-- Total Active Agents
SELECT COUNT(*) as active_agents
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'paper', 'canary');

-- Live Agents
SELECT COUNT(*) as live_agents
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'canary');

-- Circuit Breakers Open
-- (stored in deployment_state metadata)
SELECT COUNT(*)
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'canary')
  AND metadata->'__circuit_breaker__'->>'state' = 'open';

-- Total Capital Allocated
SELECT SUM(allocated_capital) as total_capital
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'paper', 'canary');
```

#### 1.2 Sharpe Ratio by Agent (Time Series)

**Panel Type:** Graph
**Time Range:** Last 7 days
**Refresh:** 5 minutes

**SQL Query:**
```sql
SELECT
  snapshot_time as time,
  agent_name as metric,
  sharpe_ratio_30d as value
FROM live_performance_snapshots
WHERE $__timeFilter(snapshot_time)
  AND sharpe_ratio_30d IS NOT NULL
ORDER BY snapshot_time;
```

**Thresholds:**
- Red: < 0.3 (retirement threshold)
- Yellow: 0.3 - 0.8
- Green: >= 0.8

#### 1.3 Drawdown by Agent (Time Series)

**Panel Type:** Graph (Stacked Area)
**Y-Axis:** Percentage (0-100%)

**SQL Query:**
```sql
SELECT
  snapshot_time as time,
  agent_name as metric,
  max_drawdown_30d as value
FROM live_performance_snapshots
WHERE $__timeFilter(snapshot_time)
  AND max_drawdown_30d IS NOT NULL
ORDER BY snapshot_time;
```

**Thresholds:**
- Green: < 10%
- Yellow: 10-20%
- Red: > 20% (retirement trigger)

#### 1.4 Live vs Backtest Divergence (Gauge)

**Panel Type:** Gauge (per agent)
**Calculation:** `(live_sharpe - backtest_sharpe) / backtest_sharpe * 100`

**SQL Query:**
```sql
SELECT
  agent_name,
  CASE
    WHEN backtest_sharpe = 0 THEN 0
    ELSE ((sharpe_ratio_30d - backtest_sharpe) / backtest_sharpe * 100)
  END as divergence_pct
FROM live_performance_snapshots
WHERE snapshot_time = (
  SELECT MAX(snapshot_time) FROM live_performance_snapshots
)
AND sharpe_ratio_30d IS NOT NULL
AND backtest_sharpe IS NOT NULL;
```

**Thresholds:**
- Green: -20% to +20% (within tolerance)
- Yellow: 20-50% (warning)
- Red: > 50% (divergent, trigger rollback)

#### 1.5 Trade Count by Agent (Bar Chart)

**Panel Type:** Bar Chart
**Time Range:** Last 24 hours

**SQL Query:**
```sql
SELECT
  agent_name,
  COUNT(*) as trade_count
FROM trades
WHERE timestamp > NOW() - INTERVAL '24 hours'
GROUP BY agent_name
ORDER BY trade_count DESC
LIMIT 20;
```

#### 1.6 Win Rate by Agent (Table)

**Panel Type:** Table
**Columns:** Agent, Trades, Win Rate, Sharpe, Drawdown, Stage

**SQL Query:**
```sql
WITH latest_snapshots AS (
  SELECT DISTINCT ON (agent_name)
    agent_name,
    sharpe_ratio_30d,
    win_rate_30d,
    total_trades_30d,
    max_drawdown_30d,
    consecutive_losses
  FROM live_performance_snapshots
  ORDER BY agent_name, snapshot_time DESC
)
SELECT
  ads.agent_name as "Agent",
  ads.deployment_mode as "Stage",
  ls.total_trades_30d as "Trades (30d)",
  ROUND(ls.win_rate_30d * 100, 1) || '%' as "Win Rate",
  ROUND(ls.sharpe_ratio_30d, 2) as "Sharpe",
  ROUND(ls.max_drawdown_30d, 1) || '%' as "Drawdown",
  ls.consecutive_losses as "Cons. Losses",
  ROUND(ads.allocated_capital, 0) as "Capital"
FROM agent_deployment_state ads
LEFT JOIN latest_snapshots ls ON ads.agent_name = ls.agent_name
WHERE ads.deployment_mode IN ('live', 'canary', 'paper')
ORDER BY ls.sharpe_ratio_30d DESC NULLS LAST;
```

**Conditional Coloring:**
- Sharpe: Red < 0.3, Yellow 0.3-0.8, Green >= 0.8
- Drawdown: Green < 10%, Yellow 10-20%, Red > 20%
- Consecutive Losses: Red >= 5

#### 1.7 Circuit Breaker Status (Status Panel)

**Panel Type:** Status List

**SQL Query:**
```sql
SELECT
  agent_name,
  metadata->'__circuit_breaker__'->>'state' as state,
  metadata->'__circuit_breaker__'->>'trip_reason' as reason,
  (metadata->'__circuit_breaker__'->>'tripped_at')::timestamptz as tripped_at
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'canary')
  AND metadata ? '__circuit_breaker__'
  AND metadata->'__circuit_breaker__'->>'state' = 'open'
ORDER BY tripped_at DESC;
```

**Display:**
- 🔴 OPEN - Trading stopped
- 🟡 HALF_OPEN - Testing recovery
- 🟢 CLOSED - Normal operation

### Variables

Create template variables for filtering:

**Agent Name:**
```sql
SELECT DISTINCT agent_name
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'canary', 'paper')
ORDER BY agent_name;
```

**Lifecycle Stage:**
```sql
SELECT DISTINCT deployment_mode
FROM agent_deployment_state
WHERE deployment_mode IN ('live', 'canary', 'paper')
ORDER BY deployment_mode;
```

## Dashboard 2: Tournament Leaderboard

### Panels

#### 2.1 Current Tournament Rankings (Table)

**SQL Query:**
```sql
SELECT
  agent_name as "Agent",
  tournament_rank as "Rank",
  ROUND(tournament_score, 4) as "Score",
  last_tournament_date as "Last Tournament",
  deployment_mode as "Stage",
  capital_tier as "Tier",
  ROUND(allocated_capital, 0) as "Capital"
FROM agent_deployment_state
WHERE tournament_rank IS NOT NULL
ORDER BY tournament_rank ASC
LIMIT 20;
```

#### 2.2 Capital Allocation by Tier (Pie Chart)

**SQL Query:**
```sql
SELECT
  CASE capital_tier
    WHEN 1 THEN 'Tier 1 (Top 3)'
    WHEN 2 THEN 'Tier 2 (4-6)'
    WHEN 3 THEN 'Tier 3 (7-9)'
    ELSE 'Tier 4 (10+)'
  END as tier,
  SUM(allocated_capital) as capital
FROM agent_deployment_state
WHERE capital_tier IS NOT NULL
  AND deployment_mode IN ('live', 'canary', 'paper')
GROUP BY capital_tier
ORDER BY capital_tier;
```

#### 2.3 Historical Tournament Scores (Time Series)

**SQL Query:**
```sql
-- Requires tournament_results table
SELECT
  tournament_date as time,
  agent_name as metric,
  score as value
FROM tournament_results
WHERE $__timeFilter(tournament_date)
ORDER BY tournament_date;
```

#### 2.4 Deployment Pipeline Status (Stat Panels)

**Metrics:**
- Agents Approved This Week
- Agents Deployed This Week
- Agents Retired This Week
- Average Time to Deployment

**Example Query (Approved This Week):**
```sql
SELECT COUNT(*)
FROM agent_deployment_state
WHERE deployment_approved_at >= NOW() - INTERVAL '7 days'
  AND deployment_approved_at IS NOT NULL;
```

## Dashboard 3: System Health

### Panels

#### 3.1 Database Connections (Time Series)

**SQL Query:**
```sql
SELECT
  NOW() as time,
  COUNT(*) as connections
FROM pg_stat_activity
WHERE datname = current_database();
```

#### 3.2 API Response Times (Time Series)

**Data Source:** Prometheus

**PromQL Query:**
```promql
histogram_quantile(0.95,
  sum(rate(http_request_duration_seconds_bucket{
    service="polytrader"
  }[5m])) by (le, endpoint)
)
```

#### 3.3 Error Rate (Time Series)

**PromQL Query:**
```promql
sum(rate(http_requests_total{
  service="polytrader",
  status=~"5.."
}[5m])) by (endpoint)
```

#### 3.4 Data Pipeline Health (Status List)

**SQL Query:**
```sql
WITH latest_collections AS (
  SELECT
    market_id,
    MAX(timestamp) as last_collection
  FROM orderbook_snapshots
  GROUP BY market_id
)
SELECT
  market_id,
  last_collection,
  NOW() - last_collection as staleness,
  CASE
    WHEN NOW() - last_collection < INTERVAL '5 minutes' THEN 'healthy'
    WHEN NOW() - last_collection < INTERVAL '15 minutes' THEN 'degraded'
    ELSE 'unhealthy'
  END as status
FROM latest_collections
ORDER BY staleness DESC
LIMIT 20;
```

## Setup Instructions

### 1. Install Grafana

```bash
# Ubuntu/Debian
sudo apt-get install -y apt-transport-https software-properties-common
sudo add-apt-repository "deb https://packages.grafana.com/oss/deb stable main"
sudo apt-get update
sudo apt-get install grafana

# Start service
sudo systemctl enable grafana-server
sudo systemctl start grafana-server
```

### 2. Configure PostgreSQL Data Source

1. Open Grafana: `http://localhost:3000` (default credentials: admin/admin)
2. Go to Configuration → Data Sources
3. Add PostgreSQL data source:
   - **Name:** Polytrader DB
   - **Host:** localhost:5432
   - **Database:** polytrader
   - **User:** (your db user)
   - **Password:** (your db password)
   - **SSL Mode:** disable (or configure as needed)
   - **TimescaleDB:** Enabled (if using TimescaleDB)

### 3. Import Dashboards

```bash
# Import dashboard JSON files (to be created)
curl -X POST http://localhost:3000/api/dashboards/db \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <api_key>" \
  -d @dashboards/agent_performance.json
```

### 4. Configure Alerts

See [ALERT_CONFIGURATION.md](./ALERT_CONFIGURATION.md)

## Maintenance

### Refresh Rates

- **Agent Performance**: 1 minute
- **Tournament Leaderboard**: 5 minutes
- **System Health**: 30 seconds

### Data Retention

Configure in Grafana settings or use PostgreSQL partitioning:

```sql
-- Keep performance snapshots for 90 days
DELETE FROM live_performance_snapshots
WHERE snapshot_time < NOW() - INTERVAL '90 days';

-- Archive to separate table before deletion
INSERT INTO live_performance_snapshots_archive
SELECT * FROM live_performance_snapshots
WHERE snapshot_time < NOW() - INTERVAL '90 days';
```

## Troubleshooting

### Issue: Queries too slow

**Solution:** Add indexes:
```sql
CREATE INDEX idx_perf_snapshots_agent_time
  ON live_performance_snapshots(agent_name, snapshot_time DESC);

CREATE INDEX idx_agent_state_mode
  ON agent_deployment_state(deployment_mode)
  WHERE deployment_mode IN ('live', 'canary', 'paper');
```

### Issue: Dashboard not updating

**Solution:**
- Check data source connection
- Verify query syntax
- Check Grafana logs: `/var/log/grafana/grafana.log`

## References

- [Grafana Documentation](https://grafana.com/docs/)
- [PostgreSQL Data Source](https://grafana.com/docs/grafana/latest/datasources/postgres/)
- [Alert Rules](./ALERT_CONFIGURATION.md)
