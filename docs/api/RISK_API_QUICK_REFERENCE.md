# Risk Management API Quick Reference

Quick reference for all risk management API endpoints.

## Base URL
```
http://localhost:8000/api/risk
```

## Endpoints

### Core Risk Status

#### GET /status
Get current risk status and metrics.

**Response**:
```json
{
  "timestamp": "2026-01-17T10:30:00Z",
  "portfolio_exposure": "5000.00",
  "portfolio_exposure_pct": 0.5,
  "current_drawdown": 0.05,
  "drawdown_status": "normal",
  "account_equity": "10000.00",
  "position_count": 5,
  "category_exposures": {
    "politics": "2000.00",
    "sports": "1500.00"
  },
  "risk_limit_utilization": 0.6,
  "alerts": []
}
```

#### GET /limits
Get current risk policy limits.

**Response**:
```json
{
  "policy_id": "default",
  "max_portfolio_exposure": "10000.00",
  "max_drawdown_threshold": 0.2,
  "max_leverage": 2.0,
  "max_position_size": "1000.00",
  "risk_per_trade": 0.02
}
```

#### GET /exposure
Get exposure breakdown by category.

**Response**:
```json
{
  "total_exposure": "5000.00",
  "total_exposure_pct": 0.5,
  "category_exposures": {
    "politics": "2000.00",
    "sports": "1500.00"
  },
  "position_count": 5
}
```

#### GET /drawdown
Get drawdown metrics.

**Response**:
```json
{
  "current_drawdown": 0.05,
  "drawdown_status": "normal",
  "account_equity": "10000.00"
}
```

### Compliance & Auditing

#### GET /violations?limit=10
Get recent risk violations.

**Query Parameters**:
- `limit` (int): Max violations to return (1-100, default: 10)

**Response**:
```json
{
  "total_violations": 3,
  "critical_violations": 1,
  "warning_violations": 2,
  "violations": [
    {
      "type": "position_size",
      "severity": "critical",
      "description": "Position size exceeds limit",
      "market_id": "0x123...",
      "actual_value": "1500.00",
      "limit_value": "1000.00"
    }
  ]
}
```

#### GET /compliance
Get compliance status.

**Response**:
```json
{
  "compliant": true,
  "compliance_score": 0.95,
  "violations": [],
  "timestamp": "2026-01-17T10:30:00Z"
}
```

#### GET /audit?format=json
Get risk audit report.

**Query Parameters**:
- `format` (string): Report format - json, csv, markdown, html (default: json)

**Response** (JSON):
```json
{
  "timestamp": "2026-01-17T10:30:00Z",
  "audit_id": "audit-123",
  "total_violations": 3,
  "critical_violations": 1,
  "findings": [...]
}
```

### Performance Attribution

#### GET /performance/strategy/{strategy_id}
Get performance metrics for a specific strategy.

**Path Parameters**:
- `strategy_id` (string): Strategy identifier

**Response**:
```json
{
  "strategy_id": "momentum",
  "metrics": {
    "total_pnl": "500.00",
    "realized_pnl": "300.00",
    "unrealized_pnl": "200.00",
    "total_return": 0.05,
    "sharpe_ratio": 1.5,
    "sortino_ratio": 2.1,
    "calmar_ratio": 3.0,
    "max_drawdown": 0.08,
    "win_rate": 0.65,
    "profit_factor": 2.5,
    "num_trades": 20,
    "avg_trade_pnl": "25.00",
    "volatility": 0.15
  },
  "market_contributions": {
    "0x123...": "250.00",
    "0x456...": "150.00"
  },
  "category_contributions": {
    "politics": "300.00",
    "sports": "200.00"
  }
}
```

#### GET /performance/portfolio
Get overall portfolio performance.

**Response**:
```json
{
  "total_pnl": "1200.00",
  "realized_pnl": "800.00",
  "unrealized_pnl": "400.00",
  "total_return": 0.12,
  "sharpe_ratio": 1.8,
  "sortino_ratio": 2.3,
  "calmar_ratio": 3.5,
  "max_drawdown": 0.06,
  "win_rate": 0.68,
  "profit_factor": 2.8,
  "num_trades": 50,
  "avg_trade_pnl": "24.00",
  "volatility": 0.12
}
```

### Risk Budgeting

#### GET /budgets
Get current risk budget allocation.

**Response**:
```json
{
  "total_capital": "10000.00",
  "total_max_exposure": "10000.00",
  "strategy_budgets": {
    "momentum": {
      "max_exposure": "3333.33",
      "max_var": "166.67",
      "max_drawdown": 0.1,
      "max_leverage": 2.0,
      "allocated_capital": "3333.33",
      "current_exposure": "2000.00",
      "utilization_pct": 0.6
    },
    "mean_reversion": {
      "max_exposure": "3333.33",
      "allocated_capital": "3333.33",
      "current_exposure": "1500.00",
      "utilization_pct": 0.45
    }
  }
}
```

#### POST /budgets/allocate
Allocate risk budgets across strategies.

**Query Parameters**:
- `method` (string): Allocation method - equal, performance, risk_parity (default: equal)

**Request Body**:
```json
{
  "strategy_ids": ["momentum", "mean_reversion", "sentiment"],
  "total_capital": 10000.0
}
```

**Response**:
```json
{
  "total_capital": "10000.00",
  "total_max_exposure": "10000.00",
  "method": "performance",
  "strategy_budgets": {
    "momentum": {
      "max_exposure": "4000.00",
      "allocated_capital": "4000.00"
    },
    "mean_reversion": {
      "max_exposure": "3500.00",
      "allocated_capital": "3500.00"
    },
    "sentiment": {
      "max_exposure": "2500.00",
      "allocated_capital": "2500.00"
    }
  }
}
```

**Allocation Methods**:
- `equal` - Equal capital to each strategy
- `performance` - Weighted by Sharpe ratio (past performance)
- `risk_parity` - Equal risk contribution (inverse volatility weighting)

### Market Regime & Dynamic Limits

#### GET /regime?volatility=0.3
Get current market regime and adjusted limits.

**Query Parameters**:
- `volatility` (float, optional): Current volatility (0.0-1.0)

**Response**:
```json
{
  "regime": "volatile",
  "volatility": 0.3,
  "stress_score": 0.6,
  "confidence": 0.85,
  "adjusted_limits": {
    "max_portfolio_exposure": "7500.00",
    "max_position_size": "750.00",
    "max_leverage": 1.5,
    "risk_per_trade": 0.015
  }
}
```

**Regime Types**:
- `normal` - 100% of base limits
- `volatile` - 75% of base limits
- `stress` - 50% of base limits
- `crisis` - 25% of base limits

## Example Usage

### cURL Examples

```bash
# Get risk status
curl "http://localhost:8000/api/risk/status"

# Get strategy performance
curl "http://localhost:8000/api/risk/performance/strategy/momentum"

# Get portfolio performance
curl "http://localhost:8000/api/risk/performance/portfolio"

# Allocate budgets (equal)
curl -X POST "http://localhost:8000/api/risk/budgets/allocate?method=equal" \
  -H "Content-Type: application/json" \
  -d '{"strategy_ids": ["momentum", "mean_reversion"], "total_capital": 10000}'

# Allocate budgets (performance-weighted)
curl -X POST "http://localhost:8000/api/risk/budgets/allocate?method=performance" \
  -H "Content-Type: application/json" \
  -d '{"strategy_ids": ["momentum", "mean_reversion"], "total_capital": 10000}'

# Get current budgets
curl "http://localhost:8000/api/risk/budgets"

# Check market regime
curl "http://localhost:8000/api/risk/regime?volatility=0.35"

# Get violations
curl "http://localhost:8000/api/risk/violations?limit=20"

# Get compliance
curl "http://localhost:8000/api/risk/compliance"

# Get audit report (JSON)
curl "http://localhost:8000/api/risk/audit?format=json"

# Get audit report (CSV)
curl "http://localhost:8000/api/risk/audit?format=csv" > audit.csv

# Get audit report (HTML)
curl "http://localhost:8000/api/risk/audit?format=html" > audit.html
```

### Python Examples

```python
import requests

BASE_URL = "http://localhost:8000/api/risk"

# Get risk status
response = requests.get(f"{BASE_URL}/status")
status = response.json()
print(f"Portfolio exposure: ${status['portfolio_exposure']}")
print(f"Drawdown: {status['current_drawdown']:.2%}")

# Get strategy performance
response = requests.get(f"{BASE_URL}/performance/strategy/momentum")
perf = response.json()
print(f"Sharpe ratio: {perf['metrics']['sharpe_ratio']:.2f}")
print(f"P&L: ${perf['metrics']['total_pnl']}")

# Allocate budgets
response = requests.post(
    f"{BASE_URL}/budgets/allocate",
    params={"method": "performance"},
    json={
        "strategy_ids": ["momentum", "mean_reversion", "sentiment"],
        "total_capital": 10000.0
    }
)
allocation = response.json()
for strategy_id, budget in allocation['strategy_budgets'].items():
    print(f"{strategy_id}: ${budget['allocated_capital']}")

# Check market regime
response = requests.get(f"{BASE_URL}/regime", params={"volatility": 0.3})
regime = response.json()
print(f"Regime: {regime['regime']}")
print(f"Max exposure: ${regime['adjusted_limits']['max_portfolio_exposure']}")
```

### JavaScript/TypeScript Examples

```typescript
const BASE_URL = "http://localhost:8000/api/risk";

// Get risk status
const status = await fetch(`${BASE_URL}/status`).then(r => r.json());
console.log(`Portfolio exposure: $${status.portfolio_exposure}`);

// Get strategy performance
const perf = await fetch(`${BASE_URL}/performance/strategy/momentum`)
  .then(r => r.json());
console.log(`Sharpe: ${perf.metrics.sharpe_ratio.toFixed(2)}`);

// Allocate budgets
const allocation = await fetch(`${BASE_URL}/budgets/allocate?method=equal`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    strategy_ids: ['momentum', 'mean_reversion'],
    total_capital: 10000
  })
}).then(r => r.json());

console.log(`Allocated: $${allocation.total_capital}`);

// Check market regime
const regime = await fetch(`${BASE_URL}/regime?volatility=0.25`)
  .then(r => r.json());
console.log(`Regime: ${regime.regime}`);
console.log(`Adjusted max exposure: $${regime.adjusted_limits.max_portfolio_exposure}`);
```

## Real-time Updates (WebSocket)

The Risk Dashboard broadcasts real-time metrics via the EventBus. Connect to the WebSocket endpoint to receive live updates:

```javascript
// Example WebSocket client
const ws = new WebSocket("ws://localhost:8000/ws/events");

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  
  if (data.event_type === "risk_alert" && data.payload.type === "dashboard_update") {
    const metrics = data.payload.metrics;
    console.log("Real-time metrics:", metrics);
    // Update your UI with latest metrics
  }
};
```

Updates are broadcast every 30 seconds by default (configurable).

## Error Responses

All endpoints return standard HTTP status codes:

- `200 OK` - Successful request
- `400 Bad Request` - Invalid parameters
- `404 Not Found` - Resource not found
- `500 Internal Server Error` - Server error

Error response format:
```json
{
  "detail": "Error description"
}
```

## Rate Limiting

No rate limiting is currently enforced, but recommended polling intervals:
- `/status`, `/exposure`, `/drawdown`: Every 5-10 seconds
- `/performance/*`: Every 30-60 seconds
- `/budgets`: Every 30-60 seconds
- `/violations`, `/compliance`: Every 1-5 minutes
- `/audit`: On-demand only

For real-time updates, use the WebSocket connection instead of polling.
