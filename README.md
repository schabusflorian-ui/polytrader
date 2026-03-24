# Polytrader

Quantitative trading platform for prediction markets. Polytrader combines multi-agent strategy competition, factor-based alpha generation, Kelly criterion portfolio optimization, and institutional-grade risk controls into a unified system that ingests real-time market data, generates trading signals, sizes positions, and executes orders — all with full observability and paper trading support.

Built for prediction markets (Polymarket, Kalshi), where binary outcome contracts create unique opportunities for statistical arbitrage, cross-platform price discrepancies, and information-flow-based strategies.

## What It Does

**Data Ingestion** — Connects to Polymarket's Gamma, CLOB, and Data APIs to continuously ingest OHLCV price bars, orderbook snapshots, market metadata, and trade flow. Covers 11,000+ markets with 190,000+ historical data points.

**Signal Generation** — 19 specialized trading agents compete in a tournament system, each running distinct strategies: probability shift detection, cross-platform arbitrage, microstructure analysis (orderbook imbalance, informed flow), time decay, and factor-based scoring across 50+ computed market factors.

**Portfolio Construction** — Hierarchical Risk Parity (HRP) optimizer builds diversified portfolios. Kelly criterion engine sizes positions using probability calibration, correlation estimation, and tail risk adjustment. Information Coefficient (IC) tracking continuously validates signal quality.

**Risk Management** — Defense-in-depth: circuit breakers halt trading on excessive drawdown, position limits cap exposure per market, kill switch for emergency stops, correlation penalties prevent concentration, and order rate limiting prevents runaway execution.

**Execution** — Validates signals against live orderbook prices before execution. Estimates slippage, scores market quality, and routes orders through the CLOB API. Paper trading mode provides realistic simulation without capital at risk.

**Observability** — OpenTelemetry distributed tracing, Prometheus-compatible metrics, Grafana dashboards, Slack/email alerting, and structured logging across all 12 Railway services.

## Architecture

```
src/polytrader/
├── core/             # Domain models (Order, Position, Signal, OHLCVBar), types, config, logging
├── data/             # Market data ingestion from Gamma/CLOB/Data APIs, OHLCV and orderbook storage
├── signals/          # Alpha signal generation, strategy framework, meta-strategy selection
├── analytics/        # Information Coefficient tracking, factor calculation, regime detection
├── risk/             # Kelly criterion sizing, position constraints, exposure management
├── portfolio/        # HRP optimization, barbell strategies, category diversification, rebalancing
├── execution/        # Orderbook-aware order validation, slippage estimation, smart routing
├── agents/           # Multi-agent tournament system with ranking, learning, and parameter versioning
├── orchestration/    # Trading loop coordination, event bus, task scheduling, state management
├── safety/           # Circuit breakers, kill switch, position limits, compliance checks, audit logging
├── backtest/         # Walk-forward analysis, Monte Carlo simulation, bias detection, parameter optimization
├── api/              # FastAPI REST + WebSocket interfaces for monitoring and control
├── intelligence/     # UMA dispute resolution monitoring, voter analysis, resolution risk prediction
├── ml/               # Category prior calculation (Bayesian shrinkage), feature extraction
├── optimization/     # A/B test manager for strategy variants, online learning, multi-armed bandit
├── strategy/         # Arbitrage signal generation with signal strength scoring
├── observability/    # OpenTelemetry metrics, distributed tracing, trading cycle instrumentation
├── monitoring/       # Alert delivery (Slack/email), SLO tracking, database performance monitoring
└── revenue/          # Liquidity reward tracking, maker rebate optimization
```

**670 Python source files | 285,000+ lines of code | 361 test files**

See [ARCHITECTURE.md](ARCHITECTURE.md) for system design decisions and ADRs (DECISION-001 through DECISION-006).

## Tech Stack

| Category | Technology | Notes |
|----------|-----------|-------|
| **Language** | Python 3.11+ | Full type hints, mypy strict mode |
| **API** | FastAPI + uvicorn | Async REST + WebSocket |
| **Database** | PostgreSQL 14+ | BRIN indexes, optional TimescaleDB compression |
| **Caching** | Redis + in-memory TTL | Shared distributed cache across services |
| **Observability** | OpenTelemetry, structlog, Grafana | Metrics, traces, structured logs, dashboards |
| **Data** | pandas, numpy, scipy | Numerical computing and statistical analysis |
| **Validation** | Pydantic v2 (strict mode) | All inputs validated at system boundaries |
| **Testing** | pytest (361 test files) | Unit, integration, performance, network markers |
| **Deployment** | Railway (Docker, 12 services) | Auto-deploy on push, health checks, cron backups |
| **Frontend** | TypeScript + Vue.js | Dashboard for monitoring and control |

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 14+
- Redis (optional, for distributed caching)

### Installation

```bash
git clone https://github.com/polytrader-org/polytrader.git
cd polytrader

python -m venv .venv
source .venv/bin/activate

pip install -e ".[dev]"

cp .env.example .env
# Edit .env with your database URL and API keys
```

### Running Tests

```bash
# Unit tests (fast, no external dependencies)
pytest tests/unit/

# With coverage report
pytest tests/unit/ --cov=src/polytrader --cov-report=term-missing

# Skip slow and network-dependent tests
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

Polytrader runs on Railway as 12 coordinated services. Each service is independently deployable with its own resource allocation, health checks, and restart policy. See [railway.toml](railway.toml) for configuration.

| Service | Purpose | Resources |
|---------|---------|-----------|
| `api` | FastAPI backend — REST endpoints + WebSocket streaming | 3 GB RAM |
| `trading loop` | Main trading orchestrator — signal generation, risk checks, order execution | 2 GB RAM |
| `data-collection` | Continuous market data ingestion from Polymarket APIs | 768 MB RAM |
| `polytrader-factors` | Pre-computes 50+ market factors on a schedule | 1.5 GB RAM |
| `orderbook-collection` | Periodic orderbook snapshots for microstructure analysis | 384 MB RAM |
| `insider-detection` | Monitors for fresh wallet activity and insider trading patterns | 768 MB RAM |
| `polytrader-whales` | Tracks large position holders and their trading activity | 384 MB RAM |
| `whale-monitoring` | Tiered whale monitoring with position snapshot tracking | 384 MB RAM |
| `polytrader-intelligence` | Analytics service for market intelligence and UMA disputes | 384 MB RAM |
| `backtest` | On-demand backtesting engine (batch, scaled to 0 when idle) | 8 GB RAM |
| `backup-daily` | Automated daily database backup (cron: 02:00 UTC) | — |
| `backup-weekly` | Automated weekly database backup (cron: Sunday 03:00 UTC) | — |

## Documentation

| Section | What You'll Find |
|---------|-----------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design decisions (ADRs), data flow diagrams, component boundaries, latency budgets |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup, code style (black/isort/ruff/mypy), testing, git workflow, PR process |
| [docs/](docs/README.md) | Full documentation index — 80+ documents organized by topic |
| [docs/guides/](docs/guides/) | Developer onboarding, environment variables, database setup, production quick start |
| [docs/architecture/](docs/architecture/) | Visual diagrams, design patterns, module boundaries, scalability planning |
| [docs/api/](docs/api/) | REST endpoint reference, API contracts, historical data access, risk API |
| [docs/trading/](docs/trading/) | Strategy development, Kelly sizing, factor-based approaches, risk controls, arbitrage |
| [docs/data/](docs/data/) | Polymarket API guide, historical data access, orderbook collection, rate limiting |
| [docs/agents/](docs/agents/) | Agent system FAQ, deployment status, competition framework, troubleshooting |
| [docs/operations/](docs/operations/) | Deployment runbook, incident response, Railway operations, alert tuning |
| [docs/ref/](docs/ref/) | Quick reference cheat sheets for services, APIs, common traps, and failed approaches |
| [examples/](examples/) | 15 working code examples covering strategies, portfolio optimization, data access, agents |

## License

MIT — See [LICENSE](LICENSE)
