# Documentation

Navigate polytrader's documentation by topic. Start with **Quick References** for operational work, or **Getting Started** if you're new to the codebase.

## Quick References

| Document | What You'll Find |
|----------|-----------------|
| [ref/SERVICES.md](ref/SERVICES.md) | Source of truth for all 12 Railway services — RAM allocation, health check endpoints, start commands, and dependencies |
| [ref/GOTCHAS.md](ref/GOTCHAS.md) | Numbered list (G-001 through G-043) of non-obvious behaviors and traps organized by domain — read before touching unfamiliar code |
| [ref/DECISION_LOG.md](ref/DECISION_LOG.md) | Rejected and failed approaches with root cause analysis — prevents repeating mistakes |
| [ref/API_QUICK_REF.md](ref/API_QUICK_REF.md) | One-page cheat sheet for Polymarket Data, Gamma, and CLOB APIs with essential endpoints, rate limits, and parameters |
| [ref/RAILWAY_QUICK_REF.md](ref/RAILWAY_QUICK_REF.md) | Railway CLI cheat sheet for checking service status, viewing logs, restarting, and deploying |

## Getting Started

| Document | What You'll Find |
|----------|-----------------|
| [guides/DEVELOPER_GUIDE.md](guides/DEVELOPER_GUIDE.md) | Code standards, project structure, component architecture, and code review process for contributors |
| [guides/ENVIRONMENT_VARIABLES.md](guides/ENVIRONMENT_VARIABLES.md) | Complete reference for all environment variables with descriptions, defaults, and per-environment configuration |
| [guides/QUICK_START_PRODUCTION.md](guides/QUICK_START_PRODUCTION.md) | Five-minute guide to deploy and run Polytrader in production with minimal configuration |
| [guides/EXPLORATION_QUICKSTART.md](guides/EXPLORATION_QUICKSTART.md) | Quick-start guide for analyzing market structure and exploring data using the exploration agent |
| [guides/USAGE_GUIDE.md](guides/USAGE_GUIDE.md) | Practical guide for creating agents, running tournaments, monitoring operations, and advanced system usage |
| [guides/POSTGRESQL_SETUP.md](guides/POSTGRESQL_SETUP.md) | Configure PostgreSQL with TimescaleDB optimizations for high-frequency writes and large-scale time-series data |
| [guides/REDIS_DEPLOYMENT.md](guides/REDIS_DEPLOYMENT.md) | Deploy Redis as shared cache across all services to reduce per-service memory usage |

## Architecture & Design

| Document | What You'll Find |
|----------|-----------------|
| [architecture/ARCHITECTURE_DIAGRAMS.md](architecture/ARCHITECTURE_DIAGRAMS.md) | Visual diagrams of system architecture, data flow, database schema, and deployment topology |
| [architecture/CODE_ORGANIZATION.md](architecture/CODE_ORGANIZATION.md) | Current code structure review with module organization analysis and improvement recommendations |
| [architecture/DESIGN_PATTERNS.md](architecture/DESIGN_PATTERNS.md) | Catalog of design patterns used throughout the codebase with examples and when to apply each |
| [architecture/MODULE_BOUNDARIES.md](architecture/MODULE_BOUNDARIES.md) | Clear module boundaries, allowed dependencies, and integration points between system components |
| [architecture/SERVICE_ARCHITECTURE.md](architecture/SERVICE_ARCHITECTURE.md) | Ground truth list of all services with their roles, resource allocation, and inter-service communication |
| [architecture/EXECUTION_FLOW.md](architecture/EXECUTION_FLOW.md) | Traces actual end-to-end order flow from signal generation through risk validation to market execution |
| [architecture/INTEGRATION_MAP.md](architecture/INTEGRATION_MAP.md) | Maps component interactions, data flows between services, and external API integration points |
| [architecture/DATA_COLLECTION_ARCHITECTURE.md](architecture/DATA_COLLECTION_ARCHITECTURE.md) | Detailed architecture of the data collection pipeline from Gamma, CLOB, and Data APIs through to storage |
| [architecture/SCALABILITY.md](architecture/SCALABILITY.md) | Scalability strategy for vertical and horizontal scaling with database and infrastructure optimization |
| [architecture/DATABASE_PERFORMANCE.md](architecture/DATABASE_PERFORMANCE.md) | Database optimization guide — BRIN indexes, TimescaleDB compression, query patterns for high-frequency writes |

## API Documentation

| Document | What You'll Find |
|----------|-----------------|
| [api/API_CONTRACTS.md](api/API_CONTRACTS.md) | Interfaces between modules — function signatures, data formats, error handling, and versioning contracts |
| [api/API_REFERENCE.md](api/API_REFERENCE.md) | Comprehensive REST API endpoint reference with authentication, request parameters, and response formats |
| [api/API_HISTORICAL_DATA.md](api/API_HISTORICAL_DATA.md) | Guide to Polymarket historical data sources, CLOB API limitations, and workarounds for resolved markets |
| [api/RISK_API_QUICK_REFERENCE.md](api/RISK_API_QUICK_REFERENCE.md) | Quick reference for risk management API — status, position limits, portfolio exposure, and circuit breaker state |
| [api/INTELLIGENCE_API.md](api/INTELLIGENCE_API.md) | Market intelligence service API — UMA dispute analysis, resolution risk scoring, and voter behavior methods |
| [api/STRATEGY_FRAMEWORK_API.md](api/STRATEGY_FRAMEWORK_API.md) | Strategy framework API — BaseStrategy interface, signal processing pipeline, and strategy lifecycle |
| [api/STRATEGY_REGISTRY_API.md](api/STRATEGY_REGISTRY_API.md) | Dynamic strategy discovery, registration, and instantiation for backtesting and live execution |

## Trading System

### Strategies & Factors
| Document | What You'll Find |
|----------|-----------------|
| [trading/STRATEGY_DEVELOPMENT.md](trading/STRATEGY_DEVELOPMENT.md) | Comprehensive guide to creating strategies using BaseStrategy — context objects, patterns, and best practices |
| [trading/STRATEGY_QUICKSTART.md](trading/STRATEGY_QUICKSTART.md) | Build your first trading strategy in five minutes with example code, registration, and backtesting |
| [trading/STRATEGY_CATALOG.md](trading/STRATEGY_CATALOG.md) | Ground truth list of all active strategies with purpose, agent assignment, and implementation file paths |
| [trading/FACTOR_BASED_STRATEGIES.md](trading/FACTOR_BASED_STRATEGIES.md) | Build strategies using 17+ market factors including smart money presence, quality, flow, and volatility signals |
| [trading/FACTOR_WEIGHT_QUICK_START.md](trading/FACTOR_WEIGHT_QUICK_START.md) | Enable and configure factor-based scoring for market filtering, ranking, and strategy selection decisions |

### Risk & Position Sizing
| Document | What You'll Find |
|----------|-----------------|
| [trading/KELLY_BET_SIZING.md](trading/KELLY_BET_SIZING.md) | Kelly Criterion engine — probability calibration, correlation estimation, portfolio optimization with tail risk |
| [trading/KELLY_OPTIMIZATION_GUIDE.md](trading/KELLY_OPTIMIZATION_GUIDE.md) | Optimize Kelly parameters through backtesting — base fraction, calibration, and regime-conditional sizing |
| [trading/ALGO_TRADING_RISK_CONTROLS_GUIDE.md](trading/ALGO_TRADING_RISK_CONTROLS_GUIDE.md) | Integrate automated stop-loss, take-profit, trailing stops, and time-based exits into strategies |
| [trading/PROFESSIONAL_RISK_MANAGEMENT.md](trading/PROFESSIONAL_RISK_MANAGEMENT.md) | Professional quant risk features — P&L attribution, performance decomposition, strategy-level analysis |
| [trading/HRP_INTEGRATION_GUIDE.md](trading/HRP_INTEGRATION_GUIDE.md) | Integrate Hierarchical Risk Parity optimizer between signal generation and trade execution for diversification |

### Signals & Microstructure
| Document | What You'll Find |
|----------|-----------------|
| [trading/UNIFIED_SIGNALS_INTEGRATION.md](trading/UNIFIED_SIGNALS_INTEGRATION.md) | Multi-source signal fusion engine — runs alongside existing infrastructure with feature flags for gradual rollout |
| [trading/MICROSTRUCTURE_QUICKSTART.md](trading/MICROSTRUCTURE_QUICKSTART.md) | Get started with orderbook strategies in three steps — imbalance reversion, informed flow, spread analysis |
| [trading/CROSS_PLATFORM_ARBITRAGE_GUIDE.md](trading/CROSS_PLATFORM_ARBITRAGE_GUIDE.md) | Deploy cross-platform arbitrage between Polymarket and Kalshi — market matching, signal generation, execution |

## Data Pipelines

| Document | What You'll Find |
|----------|-----------------|
| [data/POLYMARKET_API_GUIDE.md](data/POLYMARKET_API_GUIDE.md) | Comprehensive Polymarket API guide — Gamma, CLOB, and Data API endpoints, authentication, rate limits, and gotchas |
| [data/HISTORICAL_DATA.md](data/HISTORICAL_DATA.md) | Historical data fetching capabilities for Kalshi with client methods and programmatic access |
| [data/HISTORICAL_DATA_ACCESS_GUIDE.md](data/HISTORICAL_DATA_ACCESS_GUIDE.md) | Access 190K+ OHLCV bars covering 11K+ markets — query patterns, indicator calculation, and data quality |
| [data/ORDERBOOK_COLLECTION_GUIDE.md](data/ORDERBOOK_COLLECTION_GUIDE.md) | Start collecting orderbook snapshots — configuration, scheduling, and building microstructure history |
| [data/EXTERNAL_SERVICES.md](data/EXTERNAL_SERVICES.md) | Ground truth list of all external APIs — URLs, authentication methods, rate limits, and code locations |
| [data/RATE_LIMITING.md](data/RATE_LIMITING.md) | Global rate limiter registry — coordinating API request rates across multiple client instances |

## Agent System

| Document | What You'll Find |
|----------|-----------------|
| [agents/AUTONOMOUS_AGENTS_FAQ.md](agents/AUTONOMOUS_AGENTS_FAQ.md) | Common questions about agent strategy registration, configuration, autonomous learning, and lifecycle stages |
| [agents/AGENT_DEPLOYMENT_STATUS.md](agents/AGENT_DEPLOYMENT_STATUS.md) | Current deployment status of all trading agents with specialization areas and performance metrics |
| [agents/AGENT_HANDOFF.md](agents/AGENT_HANDOFF.md) | Backtest infrastructure handoff — tools for agents to independently run and optimize their strategies |
| [agents/AGENT_COMPETITION_SETUP.md](agents/AGENT_COMPETITION_SETUP.md) | Set up agent competition system for evolutionary strategy selection and cross-agent performance comparison |
| [agents/AGENT_BACKTEST_TROUBLESHOOTING.md](agents/AGENT_BACKTEST_TROUBLESHOOTING.md) | Common issues when backtesting agent strategies — data gaps, orderbook problems, and resolution |

## Operations & Deployment

| Document | What You'll Find |
|----------|-----------------|
| [operations/DEPLOYMENT_RUNBOOK.md](operations/DEPLOYMENT_RUNBOOK.md) | Step-by-step deployment procedures — pre-checks, database setup, service deployment, and verification |
| [operations/OPERATIONAL_RUNBOOKS.md](operations/OPERATIONAL_RUNBOOKS.md) | Day-to-day operations — starting services, deploying updates, running migrations, and recovery procedures |
| [operations/INCIDENT_RESPONSE_PLAYBOOK.md](operations/INCIDENT_RESPONSE_PLAYBOOK.md) | Production incident response — severity classification, triage procedures, and communication protocols |
| [operations/RAILWAY_OPERATIONS.md](operations/RAILWAY_OPERATIONS.md) | Railway-specific operations — service configuration, restart policies, resource allocation, and log management |
| [operations/LIVE_DEPLOYMENT_CHECKLIST.md](operations/LIVE_DEPLOYMENT_CHECKLIST.md) | Checklist for transitioning from paper trading to live — safety validation, capital limits, and monitoring |
| [operations/PAPER_TRADING_DEPLOYMENT.md](operations/PAPER_TRADING_DEPLOYMENT.md) | Deploy paper trading mode with microstructure risk controls and signal quality filtering |
| [operations/BACKTEST_CLI_USAGE.md](operations/BACKTEST_CLI_USAGE.md) | Command-line interface for running backtests, viewing results, and comparing strategies without writing Python |
| [operations/ALERT_TUNING_GUIDE.md](operations/ALERT_TUNING_GUIDE.md) | Fine-tune alert thresholds based on baseline metrics — minimize false positives while catching real issues |

Subdirectories: [runbooks/](operations/runbooks/) | [monitoring/](operations/monitoring/)
