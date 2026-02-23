# Environment Variables Reference

Complete reference for all environment variables used by Polytrader.

## Core Configuration

### `ENVIRONMENT`
- **Description**: Deployment environment
- **Default**: `development`
- **Required**: No
- **Valid Values**: `development`, `staging`, `production`
- **Example**: `ENVIRONMENT=production`

### `LOG_LEVEL`
- **Description**: Logging level
- **Default**: `INFO`
- **Required**: No
- **Valid Values**: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`
- **Example**: `LOG_LEVEL=INFO`

### `RAILWAY_LOG_LEVEL` (Railway only)
- **Description**: Override effective log level when running on Railway. When Railway env vars are present, the app defaults to `WARNING` to avoid the 500 logs/sec limit; set this to see INFO/DEBUG.
- **Default**: (none — effective level becomes WARNING on Railway)
- **Required**: No
- **Valid Values**: `DEBUG`, `INFO`, `WARNING`
- **Example**: `RAILWAY_LOG_LEVEL=INFO`
- **Note**: Use INFO or DEBUG only for short-lived debugging; high-throughput services may hit rate limits.

### `DATABASE_URL`
- **Description**: Database connection URL
- **Default**: `sqlite:///./polytrader.db`
- **Required**: Yes (for production)
- **Format**: `postgresql://user:password@host:port/database` or `sqlite:///path/to/db.db`
- **Example**: `DATABASE_URL=postgresql://polytrader:secret@localhost:5432/polytrader`
- **Railway**: For services in the same project as the Postgres plugin, use the **internal** URL (e.g. host `postgres.railway.internal` or the private URL from the plugin) so connections stay in-network and avoid proxy idle timeouts. See [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md) for pool and recycle settings.

## API Credentials

### `BROKER_API_KEY`
- **Description**: Polymarket API key
- **Default**: None
- **Required**: Yes (for live trading)
- **Example**: `BROKER_API_KEY=your_api_key_here`

### `BROKER_API_SECRET`
- **Description**: Polymarket API secret
- **Default**: None
- **Required**: Yes (for live trading)
- **Example**: `BROKER_API_SECRET=your_api_secret_here`

### `BROKER_API_PASSPHRASE`
- **Description**: Polymarket API passphrase
- **Default**: None
- **Required**: Yes (for live trading)
- **Example**: `BROKER_API_PASSPHRASE=your_passphrase_here`

## Trading Configuration

### `ENABLE_LIVE_TRADING`
- **Description**: Enable live order execution
- **Default**: `false`
- **Required**: No
- **Valid Values**: `true`, `false`
- **Example**: `ENABLE_LIVE_TRADING=false`

### `USE_PAPER_TRADING`
- **Description**: Use paper trading mode (simulated orders)
- **Default**: `true`
- **Required**: No
- **Valid Values**: `true`, `false`
- **Example**: `USE_PAPER_TRADING=true`

### `POLYTRADER_ALLOW_PAPER_FALLBACK`
- **Description**: Allow falling back to paper execution when the CLOB API fails (e.g. geo-restrictions or temporary errors). When disabled, execution fails closed and raises instead of simulating the order.
- **Default**: `false` (disallow in production; do not enable in production unless explicitly required)
- **Required**: No
- **Valid Values**: `true`, `false`
- **Example**: `POLYTRADER_ALLOW_PAPER_FALLBACK=false`
- **Note**: In production this should remain unset or `false`. Alternative env name: `FALLBACK_TO_PAPER_ON_ERROR`.

### `POLYTRADER_REALTIME_ARBITRAGE_ENABLED`
- **Description**: Enable real-time arbitrage detection via a WebSocket subscription to price/orderbook in the trading loop. When data collection is a **separate** service, set to `false` on the trading-loop (paper-trading) service to avoid a duplicate WebSocket and 100% stale `subscription_health_check` warnings.
- **Default**: `true`
- **Required**: No
- **Valid Values**: `true`, `false`
- **Example**: `POLYTRADER_REALTIME_ARBITRAGE_ENABLED=false`
- **Note**: See [TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md](audit/TRADING_LOOP_SUBSCRIPTION_HEALTH_CHECK_INVESTIGATION.md).

### Execution validator (paper-trading adjustments)

When paper trading shows 0 orders due to `spread_too_wide` or `price_too_high`, you can relax limits via these optional env vars. Unset = use defaults (unchanged behavior). See [SIGNALS_TO_TRADES_ROOT_CAUSE_CHECKLIST.md](audit/SIGNALS_TO_TRADES_ROOT_CAUSE_CHECKLIST.md) section 6.

- **`EXECUTION_VALIDATOR_MAX_SPREAD_PCT`** — Max spread pct to accept (default 10). Paper example: `20`.
- **`EXECUTION_VALIDATOR_MIN_EXECUTION_PRICE`** — Min execution price (default 0.03).
- **`EXECUTION_VALIDATOR_MAX_EXECUTION_PRICE`** — Max execution price (default 0.97). Paper example: `0.98`.
- **`EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT`** — Min net edge after costs pct (default 1.5). Paper example: `1.0`.

### Entry timing (Agent 08)

- **`AGENT_08_STRONG_SIGNAL_EARLY_ENTER`** — Signal strength >= this value → ENTER even before optimal window (default in code 0.85). Set to `0.7` for paper to reduce WAITs for signals in [0.7, 0.85). See checklist section 6.
- **`PAPER_DISABLE_ENTRY_TIMING_OPTIMIZER`** — If `true` and paper trading, entry timing is disabled (no WAIT/SKIP). Paper-only; default `false`.

## Risk Management

### `MAX_POSITION_SIZE`
- **Description**: Maximum position size in USD
- **Default**: `10000`
- **Required**: No
- **Constraints**: Must be > 0
- **Example**: `MAX_POSITION_SIZE=5000`

### `RISK_PER_TRADE`
- **Description**: Maximum risk per trade as decimal (0.02 = 2%)
- **Default**: `0.02`
- **Required**: No
- **Constraints**: 0 < value <= 1
- **Example**: `RISK_PER_TRADE=0.01`

### `MAX_LEVERAGE`
- **Description**: Maximum leverage allowed
- **Default**: `1.0`
- **Required**: No
- **Constraints**: Must be >= 1.0
- **Example**: `MAX_LEVERAGE=2.0`

### `PORTFOLIO_MAX_DRAWDOWN_PCT`
- **Description**: Portfolio-level maximum drawdown percentage (0.20 = 20%)
- **Default**: `0.20`
- **Required**: No
- **Constraints**: 0 < value < 1
- **Example**: `PORTFOLIO_MAX_DRAWDOWN_PCT=0.15`

### `STOP_LOSS_DEFAULT_PCT`
- **Description**: Default stop-loss percentage (0.10 = 10%)
- **Default**: `0.10`
- **Required**: No
- **Constraints**: 0.01 <= value <= 0.50
- **Example**: `STOP_LOSS_DEFAULT_PCT=0.08`

### `TAKE_PROFIT_DEFAULT_PCT`
- **Description**: Default take-profit percentage (0.20 = 20%)
- **Default**: `0.20`
- **Required**: No
- **Constraints**: 0.01 <= value <= 2.0
- **Example**: `TAKE_PROFIT_DEFAULT_PCT=0.25`

## Caching

### `CACHE_TYPE`
- **Description**: Cache backend type
- **Default**: `memory`
- **Required**: No
- **Valid Values**: `memory`, `redis`
- **Example**: `CACHE_TYPE=redis`

### `CACHE_MAXSIZE`
- **Description**: Maximum cache size (for in-memory cache)
- **Default**: `1000`
- **Required**: No
- **Example**: `CACHE_MAXSIZE=5000`

### `CACHE_DEFAULT_TTL`
- **Description**: Default cache TTL in seconds
- **Default**: `300`
- **Required**: No
- **Example**: `CACHE_DEFAULT_TTL=600`

### `REDIS_HOST`
- **Description**: Redis host (if using Redis cache)
- **Default**: `localhost`
- **Required**: No (Yes if CACHE_TYPE=redis)
- **Example**: `REDIS_HOST=localhost`

### `REDIS_PORT`
- **Description**: Redis port
- **Default**: `6379`
- **Required**: No
- **Example**: `REDIS_PORT=6379`

### `REDIS_DB`
- **Description**: Redis database number
- **Default**: `0`
- **Required**: No
- **Example**: `REDIS_DB=0`

### `REDIS_PASSWORD`
- **Description**: Redis password (if authentication enabled)
- **Default**: None
- **Required**: No
- **Example**: `REDIS_PASSWORD=your_redis_password`

## Monitoring & Observability

### `OTEL_EXPORTER_OTLP_ENDPOINT`
- **Description**: OpenTelemetry collector endpoint
- **Default**: `http://localhost:4317`
- **Required**: No
- **Example**: `OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4317`

### `OTEL_SERVICE_NAME`
- **Description**: Service name for tracing
- **Default**: `polytrader`
- **Required**: No
- **Example**: `OTEL_SERVICE_NAME=polytrader-prod`

## Example .env File

```bash
# Core
ENVIRONMENT=development
LOG_LEVEL=INFO
DATABASE_URL=postgresql://polytrader:password@localhost:5432/polytrader

# API Credentials (for live trading)
BROKER_API_KEY=your_key
BROKER_API_SECRET=your_secret
BROKER_API_PASSPHRASE=your_passphrase

# Trading
ENABLE_LIVE_TRADING=false
USE_PAPER_TRADING=true

# Risk Management
MAX_POSITION_SIZE=5000
RISK_PER_TRADE=0.01
MAX_LEVERAGE=1.5
PORTFOLIO_MAX_DRAWDOWN_PCT=0.15

# Caching
CACHE_TYPE=memory
CACHE_MAXSIZE=1000
CACHE_DEFAULT_TTL=300

# Monitoring
OTEL_SERVICE_NAME=polytrader-dev
```

## Production Example

```bash
# Production configuration
ENVIRONMENT=production
LOG_LEVEL=INFO
DATABASE_URL=postgresql://polytrader:secure_password@db.example.com:5432/polytrader

# API Credentials
BROKER_API_KEY=prod_api_key
BROKER_API_SECRET=prod_api_secret
BROKER_API_PASSPHRASE=prod_passphrase

# Trading (enable live trading)
ENABLE_LIVE_TRADING=true
USE_PAPER_TRADING=false

# Risk Management (conservative settings)
MAX_POSITION_SIZE=10000
RISK_PER_TRADE=0.01
MAX_LEVERAGE=1.0
PORTFOLIO_MAX_DRAWDOWN_PCT=0.10

# Caching (use Redis)
CACHE_TYPE=redis
REDIS_HOST=redis.example.com
REDIS_PORT=6379
REDIS_PASSWORD=redis_password

# Monitoring
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4317
OTEL_SERVICE_NAME=polytrader-production
```

## Validation

On startup, the system validates:
- Required variables are set (when needed)
- Values are within acceptable ranges
- Database connectivity
- File system access

See `src/polytrader/core/startup_validator.py` for validation logic.
