# Polytrader API Reference

**Generated:** 2026-02-20
**Version:** 0.1.0

This document provides a comprehensive reference for all REST API endpoints available in the Polytrader trading platform.

---

## Base URL

| Environment | Base URL |
|-------------|----------|
| Local Development | `http://localhost:8000` |
| Production | Set via `API_HOST` environment variable |

---

## Table of Contents

1. [Health & System](#health--system)
2. [Strategies](#strategies)
3. [Strategy Analytics](#strategy-analytics)
4. [Strategy Control](#strategy-control)
5. [Strategy State](#strategy-state)
6. [Data Inspection](#data-inspection)
7. [Performance Monitoring](#performance-monitoring)
8. [Testing](#testing)
9. [Accounts](#accounts)
10. [Risk Management](#risk-management)
11. [Risk Controls](#risk-controls)
12. [Risk Dashboard (WebSocket)](#risk-dashboard-websocket)
13. [Analytics - Factors](#analytics---factors)
14. [Analytics - Backtest](#analytics---backtest)
15. [Analytics - Calibration](#analytics---calibration)
16. [Analytics - CLV (Closing Line Value)](#analytics---clv-closing-line-value)
17. [Analytics - Bet Results](#analytics---bet-results)
18. [Analytics - Correlation](#analytics---correlation)
19. [Analytics - Kelly Criterion](#analytics---kelly-criterion)
20. [Analytics - Portfolio Monitor](#analytics---portfolio-monitor)
21. [Analytics - Regime](#analytics---regime)
22. [Market Intelligence](#market-intelligence)
23. [Unified Signals](#unified-signals)
24. [Cross-Platform Arbitrage](#cross-platform-arbitrage)
25. [Trader Detection](#trader-detection)
26. [UMA Resolution Intelligence](#uma-resolution-intelligence)
27. [Alerts](#alerts)
28. [Notifications](#notifications)
29. [Prometheus Metrics & Webhooks](#prometheus-metrics--webhooks)

---

## Health & System

**Source:** `/src/polytrader/api/routes/health.py`
**Prefix:** `/health`

Comprehensive health checks for all system components including database, APIs, and circuit breakers.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/health/` | Comprehensive health check for all components |
| GET | `/health/database` | Database health with pool and circuit breaker status |
| GET | `/health/apis` | Health status for all external APIs |
| GET | `/health/ready` | Kubernetes-style readiness probe |
| GET | `/health/live` | Kubernetes-style liveness probe |
| POST | `/health/migrate` | Run missing database migrations |
| POST | `/health/migrate-signal-dedup` | Run signal deduplication migration |
| POST | `/health/seed-agents` | Seed all 11 trading agents into database |
| GET | `/health/cache` | Cache health with detailed status |
| POST | `/health/cache/clear` | Clear all cache entries |
| GET | `/health/diagnostic` | Quick diagnostic of signal generation and trading activity |

### GET `/health/`

Returns overall system health status with component breakdown.

**Response:**
```json
{
  "status": "healthy|degraded|unhealthy",
  "database": "healthy",
  "gamma_api": "healthy",
  "clob_api": "healthy",
  "data_api": "healthy",
  "websocket": "healthy",
  "details": {}
}
```

---

## Strategies

**Source:** `/src/polytrader/api/routes/strategies.py`
**Prefix:** `/api/strategies`

Strategy management including listing, details, validation, and performance/health metrics.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/strategies` | List all registered strategies |
| GET | `/api/strategies/{name}` | Get strategy details with performance/health |
| POST | `/api/strategies/{name}/validate` | Validate a strategy |
| GET | `/api/strategies/{name}/performance` | Get strategy performance metrics |
| GET | `/api/strategies/{name}/health` | Get strategy health metrics |

### GET `/api/strategies`

**Response:**
```json
[
  {
    "name": "value_based_market_selection",
    "version": "1.0.0",
    "is_stateful": false,
    "description": "Value-based market selection",
    "tags": ["value", "agent_01"]
  }
]
```

---

## Strategy Analytics

**Source:** `/src/polytrader/api/routes/strategy_analytics.py`
**Prefix:** `/api/strategy-analytics`

Detailed analytics for individual strategies including time-series performance, execution timeline, and signal lifecycle tracking.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/strategy-analytics/{name}/performance-history` | Time-series performance history |
| GET | `/api/strategy-analytics/{name}/execution-timeline` | Execution timeline with timing/success |
| GET | `/api/strategy-analytics/{name}/market-regime-performance` | Performance by market regime |
| GET | `/api/strategy-analytics/{name}/signals/lifecycle` | Signal lifecycle tracking |
| GET | `/api/strategy-analytics/{name}/signals/quality-metrics` | Signal quality metrics |
| GET | `/api/strategy-analytics/compare` | Compare multiple strategies |
| GET | `/api/strategy-analytics/{name}/live-status` | Real-time strategy status |

### GET `/api/strategy-analytics/{name}/performance-history`

**Query Parameters:**
- `interval`: Aggregation interval (`hour`, `day`, `week`)
- `days_back`: Days of history (1-365)
- `metric`: Primary metric (`win_rate`, `pnl`, `sharpe`)

---

## Strategy Control

**Source:** `/src/polytrader/api/routes/strategy_control.py`
**Prefix:** `/api/strategy-control`

Enable/disable strategies, manage parameters, and control risk limits.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/strategy-control/{name}/enable` | Enable a strategy |
| POST | `/api/strategy-control/{name}/disable` | Disable a strategy |
| PUT | `/api/strategy-control/{name}/parameters` | Update strategy parameters |
| PUT | `/api/strategy-control/{name}/risk-limits` | Set strategy risk limits |
| GET | `/api/strategy-control/{name}/risk-limits` | Get strategy risk limits |
| POST | `/api/strategy-control/{name}/circuit-breaker/reset` | Reset circuit breaker |
| GET | `/api/strategy-control/{name}/status` | Get control status |

---

## Strategy State

**Source:** `/src/polytrader/api/routes/strategy_state.py`
**Prefix:** `/api/strategy-state`

CRUD operations for strategy state persistence.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/strategy-state` | List all strategy states |
| GET | `/api/strategy-state/{strategy_name}` | Get latest strategy state |
| GET | `/api/strategy-state/{strategy_name}/{version}` | Get specific version state |
| POST | `/api/strategy-state/{strategy_name}` | Save strategy state |
| DELETE | `/api/strategy-state/{strategy_name}/{version}` | Delete strategy state |

---

## Data Inspection

**Source:** `/src/polytrader/api/routes/data.py`
**Prefix:** `/api/data`

Data inspection endpoints for markets, signals, orders, trades, and positions.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/data/markets` | List markets with filters |
| GET | `/api/data/markets/{market_id}` | Get market details |
| GET | `/api/data/signals` | List signals with filters |
| GET | `/api/data/orders` | List orders with filters |
| GET | `/api/data/trades` | List trades with filters |
| GET | `/api/data/positions` | List all positions |
| GET | `/api/data/positions/{position_id}` | Get position details |

### GET `/api/data/markets`

**Query Parameters:**
- `status`: Filter by status (e.g., `open`, `closed`)
- `category`: Filter by category
- `limit`: Maximum results (1-1000)

---

## Performance Monitoring

**Source:** `/src/polytrader/api/routes/performance.py`
**Prefix:** `/api/performance`

Strategy performance metrics and health monitoring.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/performance/strategies` | List performance for all strategies |
| GET | `/api/performance/strategies/{name}` | Get specific strategy performance |
| GET | `/api/performance/health` | List health metrics for all strategies |
| GET | `/api/performance/health/{name}` | Get specific strategy health |
| GET | `/api/performance/results` | List strategy results with filters |

---

## Testing

**Source:** `/src/polytrader/api/routes/testing.py`
**Prefix:** `/api/testing`

Testing endpoints for strategy and signal validation.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/testing/strategy` | Test a strategy on specific market |
| POST | `/api/testing/signal-generation` | Test signal generation for multiple markets/strategies |
| POST | `/api/testing/trade-planning` | Test trade planning workflow |

### POST `/api/testing/strategy`

**Request Body:**
```json
{
  "strategy_name": "value_based_market_selection",
  "market_id": "0x...",
  "config": {}
}
```

---

## Accounts

**Source:** `/src/polytrader/api/routes/accounts.py`
**Prefix:** `/api/accounts`

Account management endpoints.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/accounts` | List all accounts |
| GET | `/api/accounts/{account_id}` | Get account details |
| POST | `/api/accounts` | Create a new account |
| PUT | `/api/accounts/{account_id}` | Update an account |
| POST | `/api/accounts/{account_id}/update-cash` | Update account cash balance |
| POST | `/api/accounts/{account_id}/update-equity` | Update account equity |

---

## Risk Management

**Source:** `/src/polytrader/api/routes/risk.py`
**Prefix:** `/api/risk`

Comprehensive risk management including exposure, drawdown, compliance, and correlations.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/risk/status` | Current risk status |
| GET | `/api/risk/limits` | Current risk policy limits |
| GET | `/api/risk/exposure` | Exposure breakdown |
| GET | `/api/risk/drawdown` | Drawdown metrics |
| GET | `/api/risk/violations` | Recent risk violations |
| GET | `/api/risk/compliance` | Compliance status and score |
| GET | `/api/risk/audit` | Risk audit report (json/csv/markdown/html) |
| GET | `/api/risk/performance/strategy/{strategy_id}` | Strategy performance attribution |
| GET | `/api/risk/performance/portfolio` | Portfolio performance |
| GET | `/api/risk/budgets` | Risk budget allocation |
| POST | `/api/risk/budgets/allocate` | Allocate budgets |
| GET | `/api/risk/regime` | Market regime with adjusted limits |
| GET | `/api/risk/correlations` | Correlation matrix summary |
| GET | `/api/risk/correlations/matrix` | Full correlation matrix |
| POST | `/api/risk/correlations/refresh` | Force correlation refresh |
| GET | `/api/risk/correlations/pair/{market1_id}/{market2_id}` | Pair correlation |
| GET | `/api/risk/systemic-risk/network` | Systemic risk network for visualization |
| GET | `/api/risk/systemic-risk/importance` | Systemic importance scores |
| GET | `/api/risk/systemic-risk/contagion/{market_id}` | Contagion risk analysis |

### GET `/api/risk/audit`

**Query Parameters:**
- `format`: Output format (`json`, `csv`, `markdown`, `html`)

---

## Risk Controls

**Source:** `/src/polytrader/api/routes/risk_controls.py`
**Prefix:** `/api/risk-controls`

CRUD operations for risk controls (stop-loss, take-profit, etc.).

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/risk-controls/` | Create risk control |
| GET | `/api/risk-controls/{control_id}` | Get risk control by ID |
| GET | `/api/risk-controls/position/{position_id}` | Get controls for position |
| GET | `/api/risk-controls/` | List active controls |
| PATCH | `/api/risk-controls/{control_id}` | Update control triggers |
| DELETE | `/api/risk-controls/{control_id}` | Cancel control |
| GET | `/api/risk-controls/history/triggered` | Triggered control history |
| GET | `/api/risk-controls/statistics/summary` | Control statistics |

---

## Risk Dashboard (WebSocket)

**Source:** `/src/polytrader/api/routes/risk_dashboard.py`
**Prefix:** `/api/risk`

Real-time risk metrics via WebSocket.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| WebSocket | `/api/risk/ws/risk` | Real-time risk updates (every second) |
| GET | `/api/risk/risk/heatmap` | Risk heatmap data |

### WebSocket `/api/risk/ws/risk`

Clients receive updates every second with:
- Current risk metrics
- Attribution breakdown
- Budget utilization
- Alerts

### GET `/api/risk/risk/heatmap`

**Query Parameters:**
- `dimension`: Heatmap dimension (`strategy`, `category`, `time_to_resolution`)

---

## Analytics - Factors

**Source:** `/src/polytrader/api/routes/analytics.py`
**Prefix:** `/api/analytics`

Factor analysis endpoints for market scoring and regression.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/factors/market/{market_id}` | Get factor scores for a market |
| GET | `/api/analytics/factors/markets/top` | Get top markets by factor |
| GET | `/api/analytics/factors/daily-returns` | Get daily factor returns |
| GET | `/api/analytics/factors/exposure/market/{market_id}` | Get market factor exposure |
| POST | `/api/analytics/factors/calculate` | Calculate factors for all active markets |
| GET | `/api/analytics/factors/summary` | Get factor summary statistics |

---

## Analytics - Backtest

**Source:** `/src/polytrader/api/routes/backtest.py`
**Prefix:** `/api/analytics/backtest`

Access to historical backtest results, equity curves, and walk-forward analysis.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/backtest/results` | List historical backtest results |
| GET | `/api/analytics/backtest/results/{backtest_id}` | Get detailed backtest results |
| GET | `/api/analytics/backtest/comparison` | Compare multiple backtests |
| GET | `/api/analytics/backtest/metrics/historical` | Historical metric progression |

---

## Analytics - Calibration

**Source:** `/src/polytrader/api/routes/calibration.py`
**Prefix:** `/api/analytics/calibration`

Strategy probability calibration analysis (Jim Simons methodology).

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/calibration/strategies` | List calibration metrics for all strategies |
| GET | `/api/analytics/calibration/strategy/{strategy_name}` | Get strategy calibration metrics |
| GET | `/api/analytics/calibration/predictions/recent` | Get recent predictions |
| GET | `/api/analytics/calibration/comparison` | Compare strategy calibrations |

---

## Analytics - CLV (Closing Line Value)

**Source:** `/src/polytrader/api/routes/clv.py`
**Prefix:** `/api/analytics/clv`

CLV tracking for edge verification (Ed Thorp methodology).

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/clv/summary` | Get CLV summary statistics |
| GET | `/api/analytics/clv/recent` | Get recent CLV records |
| GET | `/api/analytics/clv/history` | Get CLV history over time |

### GET `/api/analytics/clv/summary`

CLV (Closing Line Value) is the gold standard for measuring betting edge. Positive CLV means consistently getting better prices than the closing line.

---

## Analytics - Bet Results

**Source:** `/src/polytrader/api/routes/bet_results.py`
**Prefix:** `/api/analytics/bet-results`

Win/loss tracking and performance analysis.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/bet-results/summary` | Get bet performance summary |
| GET | `/api/analytics/bet-results/recent` | Get recent bet results |
| GET | `/api/analytics/bet-results/history` | Get bet performance history |

---

## Analytics - Correlation

**Source:** `/src/polytrader/api/routes/correlation.py`
**Prefix:** `/api/analytics/correlation`

Market correlation analysis including matrix, clusters, and portfolio risk.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/correlation/matrix` | Get correlation matrix for all active markets |
| GET | `/api/analytics/correlation/pairs/highly-correlated` | Get highly correlated market pairs |
| GET | `/api/analytics/correlation/clusters` | Get correlation clusters |
| GET | `/api/analytics/correlation/portfolio-risk` | Calculate portfolio correlation risk |

---

## Analytics - Kelly Criterion

**Source:** `/src/polytrader/api/routes/kelly.py`
**Prefix:** `/api/analytics/kelly`

Kelly-based bet sizing calculations and portfolio optimization.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/api/analytics/kelly/calculate-position` | Calculate optimal position size |
| POST | `/api/analytics/kelly/optimize-portfolio` | Optimize portfolio allocations |
| GET | `/api/analytics/kelly/config` | Get current Kelly configuration |

### POST `/api/analytics/kelly/calculate-position`

**Request Body:**
```json
{
  "market_id": "0x...",
  "entry_price": 0.5,
  "win_probability": 0.65,
  "strategy_confidence": 0.7,
  "account_equity": 10000.0,
  "signal_strength": 0.5,
  "signal_direction": "BUY"
}
```

---

## Analytics - Portfolio Monitor

**Source:** `/src/polytrader/api/routes/portfolio_monitor.py`
**Prefix:** `/api/analytics/portfolio`

Real-time portfolio tracking with positions and correlations.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/portfolio/positions` | Get all active positions |
| GET | `/api/analytics/portfolio/summary` | Get portfolio summary metrics |
| GET | `/api/analytics/portfolio/correlations` | Get position correlations |

---

## Analytics - Regime

**Source:** `/src/polytrader/api/routes/regime.py`
**Prefix:** `/api/analytics/regime`

Market regime classification and analysis.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/analytics/regime/current` | Current market regime classification |
| GET | `/api/analytics/regime/historical` | Historical regime data with statistics |
| GET | `/api/analytics/regime/transitions` | Regime transition analysis |

---

## Market Intelligence

**Source:** `/src/polytrader/api/routes/intelligence.py`
**Prefix:** `/api/intelligence`

Market intelligence including structure analysis, statistics, patterns, and insights.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/intelligence/structure` | Market structure analysis |
| GET | `/api/intelligence/statistics` | Statistical analysis of markets |
| GET | `/api/intelligence/patterns` | Pattern detection |
| GET | `/api/intelligence/insights` | Strategic insights |
| GET | `/api/intelligence/report` | Full market intelligence report |
| GET | `/api/intelligence/continuous/markets` | Get tracked markets with intelligence |
| GET | `/api/intelligence/continuous/market/{market_id}` | Get market intelligence |
| GET | `/api/intelligence/continuous/opportunities` | Get trading opportunities |
| GET | `/api/intelligence/continuous/quality/top` | Get top quality markets |
| GET | `/api/intelligence/continuous/anomalies` | Get recent anomalies |
| GET | `/api/intelligence/continuous/stats` | Get intelligence service statistics |
| GET | `/api/intelligence/markets/{market_id}/whale-activity` | Get market whale activity |
| GET | `/api/intelligence/markets/{market_id}/insider-risk` | Get insider trading risk |
| GET | `/api/intelligence/insider-alerts` | Get insider trading alerts |
| GET | `/api/intelligence/whales/top` | Get top whale traders |

---

## Unified Signals

**Source:** `/src/polytrader/api/routes/unified_signals.py`
**Prefix:** `/api/unified-signals`

Aggregated signals from all strategies with ranking.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/unified-signals/` | Get top-ranked unified signals |
| GET | `/api/unified-signals/{signal_id}` | Get signal detail |
| GET | `/api/unified-signals/market/{market_id}` | Get market signals |
| GET | `/api/unified-signals/performance/summary` | Get performance metrics |
| GET | `/api/unified-signals/sources` | Get signal sources |

---

## Cross-Platform Arbitrage

**Source:** `/src/polytrader/api/routes/cross_platform.py`
**Prefix:** `/api/cross-platform`

Market matching and arbitrage opportunity detection across platforms.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/cross-platform/matches/pending` | Get matches requiring verification |
| POST | `/api/cross-platform/matches/{match_id}/verify` | Verify or reject a match |
| GET | `/api/cross-platform/matches/verified` | Get verified matches |
| GET | `/api/cross-platform/matches/{match_id}` | Get specific match by ID |
| GET | `/api/cross-platform/arbitrage/opportunities` | Get current arbitrage opportunities |
| POST | `/api/cross-platform/matches/{match_id}/deactivate` | Deactivate a match |

### GET `/api/cross-platform/arbitrage/opportunities`

**Query Parameters:**
- `min_differential`: Minimum price differential (0.0-1.0)
- `platform`: Filter by platform
- `limit`: Maximum results (1-100)

---

## Trader Detection

**Source:** `/src/polytrader/api/routes/trader_detection.py`
**Prefix:** `/api/traders`

Trader profiling, insider detection, and whale tracking.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/traders/detection/status` | Detection service status |
| GET | `/api/traders/detection/recent` | Recently discovered traders |
| GET | `/api/traders/profiles` | Trader profiles with filters |
| GET | `/api/traders/profiles/{address}` | Specific trader profile |
| GET | `/api/traders/alerts/insider` | Insider trading alerts |
| GET | `/api/traders/fresh-wallets` | Fresh wallet activity |
| WebSocket | `/api/traders/ws/alerts` | Real-time trader alerts |

---

## UMA Resolution Intelligence

**Source:** `/src/polytrader/api/routes/uma.py`
**Prefix:** `/api/uma`

UMA dispute tracking and resolution prediction.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/uma/disputes` | Get active UMA disputes |
| GET | `/api/uma/disputes/{dispute_id}` | Get dispute details |
| GET | `/api/uma/disputes/{dispute_id}/prediction` | Predict dispute outcome |
| GET | `/api/uma/disputes/market/{market_id}` | Get market disputes |
| GET | `/api/uma/voters/{voter_address}` | Get voter profile |
| GET | `/api/uma/voters/whales` | Get whale voters |
| GET | `/api/uma/voters/influential/{dispute_id}` | Get influential voters for dispute |
| GET | `/api/uma/risk/{market_id}` | Get resolution risk assessment |
| POST | `/api/uma/risk/{market_id}/assess` | Create new risk assessment |
| GET | `/api/uma/risk/high-risk-markets` | Get high-risk markets |

---

## Alerts

**Source:** `/src/polytrader/api/routes/alerts.py`
**Prefix:** `/api/alerts`

In-app alerting system.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/alerts/summary` | Get alerts summary by severity |
| GET | `/api/alerts` | List alerts with filters |
| GET | `/api/alerts/active` | Get active (unresolved) alerts |
| POST | `/api/alerts/{alert_id}/acknowledge` | Acknowledge an alert |
| POST | `/api/alerts/{alert_id}/resolve` | Resolve an alert |

---

## Notifications

**Source:** `/src/polytrader/api/routes/notifications.py`
**Prefix:** `/api/notifications`

Notification system (stub for compatibility).

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/notifications/summary` | Get notifications summary |
| GET | `/api/notifications` | List notifications |

---

## Prometheus Metrics & Webhooks

**Source:** `/src/polytrader/api/routes/metrics.py`, `/src/polytrader/api/routes/prometheus_webhook.py`
**Prefix:** `/api/metrics`, `/api/prometheus`

Prometheus-compatible metrics and alerting webhooks.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/metrics` | Export metrics in Prometheus format |
| POST | `/api/prometheus/webhook` | Receive Prometheus Alertmanager alerts |
| POST | `/api/prometheus/webhook/test` | Create test alert |

### GET `/api/metrics`

Returns metrics in Prometheus format including:
- Latency metrics by operation
- Slippage metrics
- Execution quality metrics
- Strategy performance metrics
- Strategy health metrics

---

## Error Handling

All endpoints return errors in the following format:

```json
{
  "detail": "Error message description",
  "type": "ExceptionType",
  "traceback": "Full traceback (development only)"
}
```

Common HTTP status codes:
- `200`: Success
- `400`: Bad request (invalid parameters)
- `404`: Resource not found
- `500`: Internal server error
- `503`: Service unavailable (used by health probes)

---

## Authentication

Currently, the API does not require authentication. All endpoints are accessible without credentials. This is appropriate for internal use but should be secured before production deployment with external access.

---

## Rate Limiting

No rate limiting is currently implemented. For production deployment, consider adding rate limiting middleware.

---

## Notes for Developers

1. **Database Operations**: Many endpoints use `asyncio.to_thread()` to prevent blocking the event loop while the async repository support is being developed.

2. **WebSocket Endpoints**: The risk dashboard and trader detection modules provide WebSocket endpoints for real-time updates. Connect using standard WebSocket protocols.

3. **Pagination**: Most list endpoints support `limit` parameter for pagination. Use `offset` where available for cursor-based pagination.

4. **Date Formats**: All timestamps are in ISO 8601 format (UTC). Use the `since` parameter where available to filter by time.

5. **Decimal Precision**: Financial values (prices, quantities, P&L) are handled with `Decimal` precision. API responses convert these to floats for JSON compatibility.
