# WebSocket Health Monitoring Architecture

## Overview

The WebSocket health monitoring system provides visibility into real-time data collection status across Polytrader's distributed service architecture.

## Problem Statement

Previously, the `/health/websocket` endpoint on the API service always showed "unknown" status because:

1. **Separate Processes**: API service and data-collection service run in separate containers
2. **Process-Local Stats**: `WebSocketStats` is a global singleton within each process
3. **Monitoring Gap**: API's health endpoint couldn't see data-collection's WebSocket connection

## Solution Architecture

### Multi-Service Health Endpoints

Each service now exposes its own health endpoints:

#### API Service (`api`)
- **URL**: `https://polytrader-production-f895.up.railway.app`
- **Port**: Railway's `$PORT` (exposed publicly)
- **Endpoints**:
  - `/health` - Overall API service health
  - `/health/database` - Database connection pool stats
  - `/health/apis` - External API health (Gamma, CLOB, Data)
  - `/health/cache` - Redis cache health

#### Data Collection Service (`data-collection`)
- **URL**: Internal Railway service URL
- **Port**: Railway's `$PORT` (8001 locally, Railway-assigned in production)
- **Endpoints**:
  - `/health` - Overall data-collection health (database + websocket)
  - `/health/websocket` - **Real WebSocket connection status**
  - `/health/live` - Liveness probe for Railway health checks

### Implementation

#### 1. Health Server Module

Location: [`src/polytrader/data/ingestion/health_server.py`](../src/polytrader/data/ingestion/health_server.py)

- Lightweight HTTP server using `aiohttp`
- Runs alongside data collection tasks in the same process
- Reads `WebSocketStats` from the actual WebSocket connection
- Provides detailed connection metrics

#### 2. Integration

Location: [`scripts/core/start/start_unified_collection.py`](../scripts/core/start/start_unified_collection.py)

```python
# Health server starts automatically with data-collection service
health_server = await run_health_server(port=health_port)
```

**Port Configuration:**
- Uses `$PORT` environment variable (Railway sets this automatically)
- Falls back to `$HEALTH_PORT` if set
- Default: 8001 for local development

#### 3. Health Check Endpoints

##### `/health/websocket`

**Returns:**
```json
{
  "ok": true,
  "status": "healthy|degraded|unhealthy|unknown",
  "connected": true,
  "uptime_seconds": 3456.2,
  "active_subscriptions": 32,
  "connection_stats": {
    "total_connects": 5,
    "total_disconnects": 4,
    "total_reconnects": 3,
    "connection_failures": 1,
    "current_reconnect_attempt": 0
  },
  "message_stats": {
    "received": 125432,
    "sent": 142,
    "errors": 2
  },
  "service": "data-collection"
}
```

**Status Logic:**
- `healthy`: Connected with <5 failures
- `degraded`: Connected but >5 failures
- `unhealthy`: Disconnected but had previous connections
- `unknown`: Never connected

##### `/health/live`

**Returns:**
```json
{
  "alive": true,
  "service": "data-collection"
}
```

**Purpose**: Kubernetes-style liveness probe
- Railway uses this for health checks
- Returns 200 if database is reachable
- Returns 503 if database connection fails

##### `/health`

**Returns:**
```json
{
  "ok": true,
  "status": "healthy|degraded|unhealthy",
  "service": "data-collection",
  "uptime_seconds": 3456.2,
  "components": {
    "database": "healthy",
    "websocket": "healthy"
  },
  "websocket_stats": {
    "connected": true,
    "active_subscriptions": 32,
    "messages_received": 125432
  }
}
```

**Purpose**: Overall service health combining all components

## Deployment Configuration

### Railway Configuration

**File**: [`railway.toml`](../railway.toml)

```toml
[[services]]
name = "data-collection"
# ...

[services.deploy]
healthcheckPath = "/health/live"
healthcheckTimeout = 30
```

**Environment Variables** (set in Railway dashboard):
- `PORT`: Automatically set by Railway (e.g., 8080)
- `HEALTH_PORT`: Optional override (defaults to `$PORT`)

### Testing Locally

**Run the test script:**
```bash
python3 scripts/test_health_server.py
```

**Expected output:**
```
Testing Data Collection Health Server...
✓ Health server started on http://127.0.0.1:18001

Testing /health/websocket...
  ✓ WebSocket status: unknown  # Expected when no WebSocket running
  ✓ Connected: False

Testing /health/live...
  ✓ Alive: True

Testing /health...
  ✓ Overall status: degraded  # Database healthy, WebSocket not running
```

**Manual testing:**
```bash
# Start data collection service
python scripts/core/start/start_unified_collection.py

# In another terminal, check health
curl http://localhost:8001/health/websocket
curl http://localhost:8001/health/live
curl http://localhost:8001/health
```

## Monitoring in Production

### Checking WebSocket Status

**Option 1: Direct health endpoint** (if exposed):
```bash
curl https://data-collection.railway.app/health/websocket
```

**Option 2: Via Railway CLI**:
```bash
railway logs --service data-collection | grep "websocket"
```

**Option 3: Railway dashboard**:
- Navigate to data-collection service
- Check "Deployments" tab for health check status

### Expected Behavior

#### Healthy Data Collection
```json
{
  "status": "healthy",
  "connected": true,
  "active_subscriptions": 32,
  "messages_received": 150000+
}
```

#### Degraded (Reconnecting)
```json
{
  "status": "degraded",
  "connected": true,
  "connection_failures": 6,
  "total_reconnects": 5
}
```

#### Unhealthy (Disconnected)
```json
{
  "status": "unhealthy",
  "connected": false,
  "connection_failures": 10
}
```

## Troubleshooting

### Health Endpoint Not Responding

**Symptoms:**
- Cannot reach `/health/websocket` endpoint
- Connection refused or timeout

**Diagnosis:**
1. Check if data-collection service is running:
   ```bash
   railway logs --service data-collection | tail -20
   ```

2. Look for health server startup log:
   ```
   data_collection_health_server_started port=8001
   ```

3. Check port configuration:
   ```bash
   railway variables --service data-collection | grep PORT
   ```

**Resolution:**
- Ensure `$PORT` is set by Railway
- Check for health server startup errors in logs
- Verify no port conflicts with other services

### WebSocket Shows "Unknown" Status

**Symptoms:**
- Health endpoint returns `status: "unknown"`
- `total_connects: 0`

**Diagnosis:**
1. Check if WebSocket connection is being initiated:
   ```bash
   railway logs --service data-collection | grep "websocket"
   ```

2. Look for connection attempt logs:
   ```
   websocket_connecting url=wss://...
   websocket_connected subscriptions=32
   ```

3. Check if markets exist for subscription:
   ```bash
   railway run --service data-collection 'psql $DATABASE_URL -c "SELECT COUNT(*) FROM markets WHERE status='\''open'\'';"'
   ```

**Common Causes:**
- No markets found for subscription (empty database)
- WebSocket URL unreachable (network issue)
- Circuit breaker open after failures

**Resolution:**
- Ensure market discovery has run (populate markets table)
- Check external network connectivity
- Review circuit breaker state in logs

### WebSocket Frequently Disconnecting

**Symptoms:**
- `connection_failures` increasing
- High `total_reconnects` count

**Diagnosis:**
1. Check reconnection logs:
   ```bash
   railway logs --service data-collection | grep "reconnect"
   ```

2. Review failure reasons:
   ```bash
   railway logs --service data-collection | grep "websocket.*error"
   ```

**Common Causes:**
- Network instability
- Too many subscriptions (rate limiting)
- Keepalive timeout (idle connection closed)

**Resolution:**
- Reduce subscription count (lower limits in config)
- Increase reconnect backoff
- Check Polymarket WebSocket service status

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────┐
│                     Railway Deployment                   │
├─────────────────────────────────────────────────────────┤
│                                                           │
│  ┌──────────────────┐         ┌─────────────────────┐  │
│  │   API Service    │         │ Data Collection     │  │
│  │                  │         │    Service          │  │
│  │  Port: $PORT     │         │  Port: $PORT        │  │
│  │                  │         │                     │  │
│  │  /health         │         │  /health            │  │
│  │  /health/apis    │         │  /health/websocket  │◄─┼─── Monitors
│  │  /health/cache   │         │  /health/live       │  │    WebSocket
│  │  /health/database│         │                     │  │    in same
│  │                  │         │  ┌───────────────┐  │  │    process
│  │  ✗ No WebSocket  │         │  │  WebSocket    │  │  │
│  │    in this       │         │  │  Client       │  │  │
│  │    process       │         │  │               │  │  │
│  └──────────────────┘         │  │  Connected to │  │  │
│           │                   │  │  Polymarket   │  │  │
│           │                   │  └───────────────┘  │  │
│           │                   │         │           │  │
│           ▼                   │         ▼           │  │
│    ┌──────────────┐           │  ┌──────────────┐  │  │
│    │   Database   │◄──────────┼──┤   Database   │  │  │
│    │  (Postgres)  │           │  │  (Postgres)  │  │  │
│    └──────────────┘           │  └──────────────┘  │  │
│                                └─────────────────────┘  │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

## Key Takeaways

1. **Per-Service Monitoring**: Each service exposes its own health endpoints
2. **Process-Local Stats**: WebSocket stats are only visible within the process that owns the connection
3. **Dedicated Health Server**: Data-collection service runs a lightweight health server alongside data collection tasks
4. **Railway Integration**: Health checks use `/health/live` for service liveness detection
5. **No Cross-Process Sharing**: API service no longer attempts to report WebSocket status (it doesn't have a connection)

## Related Documentation

- [Service Architecture](SERVICE_ARCHITECTURE.md) - All services and their roles
- [WebSocket Client Implementation](../src/polytrader/data/polymarket/websocket_client.py)
- [Trading Loop Subscription Health Check](audit/TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md)

## Migration Notes

**Before (Incorrect):**
- API service `/health/websocket` showed "unknown"
- No way to monitor actual WebSocket connection status
- Confusion about whether WebSocket was working

**After (Correct):**
- Data-collection service exposes `/health/websocket` with real stats
- API service no longer reports WebSocket (doesn't have one)
- Clear separation of concerns by service

## Future Enhancements

Potential improvements to consider:

1. **Service Registry**: Central registry tracking all service health endpoints
2. **Aggregated Dashboard**: Collect health from all services into single view
3. **Historical Metrics**: Store health check results for trending analysis
4. **Alerting**: Proactive alerts when WebSocket becomes unhealthy
5. **Metrics Export**: Expose Prometheus metrics from health server
