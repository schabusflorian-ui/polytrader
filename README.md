# Polytrader

Quantitative trading platform for prediction markets. Multi-agent system with factor-based alpha generation, Kelly criterion position sizing, and professional-grade risk controls.

## Highlights

- **Multi-Agent Architecture** — 19 specialized trading agents with ensemble signal fusion and competitive tournament selection
- **Factor-Based Alpha** — 50+ computed factors with information coefficient tracking and adaptive weight optimization
- **Kelly Criterion Sizing** — Full Kelly portfolio optimization with correlation-aware constraints and tail risk adjustments
- **Professional Risk Controls** — Circuit breakers, drawdown limits, correlation penalties, and tail risk monitoring
- **Real-Time Execution** — WebSocket price feeds, orderbook analysis, and smart order routing with slippage modeling
- **Full Observability** — OpenTelemetry tracing, structured logging, Grafana dashboards, and alerting

## Architecture

```
src/polytrader/
├── core/             # Domain models, shared types, logging, configuration
├── signals/          # Alpha signal generation, factor computation, strategy registry
├── risk/             # Kelly bet sizing, position limits, circuit breakers
├── execution/        # Order management, broker integration, smart routing
├── agents/           # Multi-agent trading system (19 specialized agents)
├── portfolio/        # HRP optimization, portfolio construction, rebalancing
├── analytics/        # Factor calculation, market analysis, regime detection
├── data/             # Market data ingestion, OHLCV, orderbooks, storage
├── orchestration/    # Trading loop coordination, paper trading mode
├── backtest/         # Historical simulation engine with realistic fills
├── api/              # FastAPI REST and WebSocket interfaces
├── safety/           # Risk controls, circuit breakers, drawdown protection
├── intelligence/     # Insider detection, whale tracking, market intelligence
├── observability/    # OpenTelemetry metrics, tracing, structured logging
├── monitoring/       # Alerting, dashboards, health checks
├── ml/               # Machine learning models for regime detection
├── optimization/     # Portfolio and parameter optimization
└── strategy/         # Strategy framework and lifecycle management
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for system design decisions and ADRs.

## Tech Stack

| Category | Technology |
|----------|-----------|
| **Language** | Python 3.11+ |
| **API** | FastAPI + uvicorn |
| **Database** | PostgreSQL (async via SQLAlchemy + asyncpg) |
| **Caching** | Redis (distributed) + in-memory TTL caches |
| **Observability** | OpenTelemetry, structlog, Grafana |
| **Data** | pandas, numpy, scipy |
| **Validation** | Pydantic v2 (strict mode) |
| **Testing** | pytest (360+ test files) |
| **Deployment** | Railway (Docker-based, 12 services) |
| **Frontend** | TypeScript + Vue.js |

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 14+
- Redis (optional)

### Installation

```bash
git clone https://github.com/schabusflorian-ui/polytrader.git
cd polytrader

python -m venv .venv
source .venv/bin/activate

pip install -e ".[dev]"

cp .env.example .env
# Edit .env with your configuration
```

### Running Tests

```bash
# Unit tests
pytest tests/unit/

# With coverage
pytest tests/unit/ --cov=src/polytrader --cov-report=term-missing

# Skip slow/network tests
pytest tests/unit/ -m "not slow and not network"
```

### Running the API

```bash
uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000
```

### Local Development Stack

```bash
# Start PostgreSQL, Redis, Prometheus, Grafana
docker-compose up -d
```

## Deployment

The platform runs on Railway with 12 services. See [railway.toml](railway.toml) for service configuration and [docs/operations/](docs/operations/) for deployment guides.

| Service | Purpose |
|---------|---------|
| `api` | FastAPI backend (REST + WebSocket) |
| `trading loop` | Trading orchestrator (paper trading mode) |
| `data-collection` | Market data ingestion |
| `polytrader-factors` | Factor pre-computation |
| `orderbook-collection` | Orderbook snapshots |
| `insider-detection` | Fresh wallet detection |
| `polytrader-whales` | Whale tracking |
| `whale-monitoring` | Tiered whale monitoring |
| `polytrader-intelligence` | Analytics service |
| `backtest` | On-demand research (batch) |

## Documentation

| Section | Description |
|---------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design, ADRs, data flow |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup, code style, PR process |
| [docs/](docs/README.md) | Full documentation index |
| [docs/guides/](docs/guides/) | Developer onboarding and setup |
| [docs/architecture/](docs/architecture/) | Design patterns and module boundaries |
| [docs/api/](docs/api/) | API contracts and references |
| [docs/trading/](docs/trading/) | Strategies, risk, signals, arbitrage |
| [docs/data/](docs/data/) | Data pipelines and market data |
| [docs/agents/](docs/agents/) | Agent system documentation |
| [docs/operations/](docs/operations/) | Deployment, monitoring, runbooks |
| [docs/ref/](docs/ref/) | Quick references and cheat sheets |
| [examples/](examples/) | Working code examples |

## License

MIT — See [LICENSE](LICENSE)
