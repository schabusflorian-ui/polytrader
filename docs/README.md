# Documentation

Navigate polytrader's documentation by topic.

## Quick References

| Document | Purpose |
|----------|---------|
| [ref/SERVICES.md](ref/SERVICES.md) | Service registry (all Railway services) |
| [ref/GOTCHAS.md](ref/GOTCHAS.md) | Common traps and non-obvious behaviors |
| [ref/DECISION_LOG.md](ref/DECISION_LOG.md) | Failed approaches and why they didn't work |
| [ref/API_QUICK_REF.md](ref/API_QUICK_REF.md) | External API cheat sheet |
| [ref/RAILWAY_QUICK_REF.md](ref/RAILWAY_QUICK_REF.md) | Railway CLI cheat sheet |

## Getting Started

| Document | Purpose |
|----------|---------|
| [guides/DEVELOPER_GUIDE.md](guides/DEVELOPER_GUIDE.md) | Developer onboarding |
| [guides/ENVIRONMENT_VARIABLES.md](guides/ENVIRONMENT_VARIABLES.md) | Configuration reference |
| [guides/QUICK_START_PRODUCTION.md](guides/QUICK_START_PRODUCTION.md) | Production quick start |
| [guides/EXPLORATION_QUICKSTART.md](guides/EXPLORATION_QUICKSTART.md) | Exploring the codebase |
| [guides/USAGE_GUIDE.md](guides/USAGE_GUIDE.md) | General usage |
| [guides/POSTGRESQL_SETUP.md](guides/POSTGRESQL_SETUP.md) | Database setup |
| [guides/REDIS_DEPLOYMENT.md](guides/REDIS_DEPLOYMENT.md) | Cache setup |

## Architecture & Design

| Document | Purpose |
|----------|---------|
| [architecture/ARCHITECTURE_DIAGRAMS.md](architecture/ARCHITECTURE_DIAGRAMS.md) | System diagrams |
| [architecture/CODE_ORGANIZATION.md](architecture/CODE_ORGANIZATION.md) | Code structure |
| [architecture/DESIGN_PATTERNS.md](architecture/DESIGN_PATTERNS.md) | Design patterns used |
| [architecture/MODULE_BOUNDARIES.md](architecture/MODULE_BOUNDARIES.md) | Module organization |
| [architecture/SERVICE_ARCHITECTURE.md](architecture/SERVICE_ARCHITECTURE.md) | Service architecture |
| [architecture/EXECUTION_FLOW.md](architecture/EXECUTION_FLOW.md) | Execution flow |
| [architecture/INTEGRATION_MAP.md](architecture/INTEGRATION_MAP.md) | Integration overview |
| [architecture/DATA_COLLECTION_ARCHITECTURE.md](architecture/DATA_COLLECTION_ARCHITECTURE.md) | Data pipelines |
| [architecture/SCALABILITY.md](architecture/SCALABILITY.md) | Scaling considerations |
| [architecture/DATABASE_PERFORMANCE.md](architecture/DATABASE_PERFORMANCE.md) | Database tuning |

## API Documentation

| Document | Purpose |
|----------|---------|
| [api/API_CONTRACTS.md](api/API_CONTRACTS.md) | Internal API contracts |
| [api/API_REFERENCE.md](api/API_REFERENCE.md) | Endpoint reference |
| [api/API_HISTORICAL_DATA.md](api/API_HISTORICAL_DATA.md) | Historical data API |
| [api/RISK_API_QUICK_REFERENCE.md](api/RISK_API_QUICK_REFERENCE.md) | Risk API reference |
| [api/INTELLIGENCE_API.md](api/INTELLIGENCE_API.md) | Intelligence API |
| [api/STRATEGY_FRAMEWORK_API.md](api/STRATEGY_FRAMEWORK_API.md) | Strategy framework API |
| [api/STRATEGY_REGISTRY_API.md](api/STRATEGY_REGISTRY_API.md) | Strategy registry API |

## Trading System

### Strategies & Factors
| Document | Purpose |
|----------|---------|
| [trading/STRATEGY_DEVELOPMENT.md](trading/STRATEGY_DEVELOPMENT.md) | Building strategies |
| [trading/STRATEGY_QUICKSTART.md](trading/STRATEGY_QUICKSTART.md) | Strategy quick start |
| [trading/STRATEGY_CATALOG.md](trading/STRATEGY_CATALOG.md) | Available strategies |
| [trading/FACTOR_BASED_STRATEGIES.md](trading/FACTOR_BASED_STRATEGIES.md) | Factor-based approaches |
| [trading/FACTOR_WEIGHT_QUICK_START.md](trading/FACTOR_WEIGHT_QUICK_START.md) | Factor weight setup |

### Risk & Position Sizing
| Document | Purpose |
|----------|---------|
| [trading/KELLY_BET_SIZING.md](trading/KELLY_BET_SIZING.md) | Kelly criterion sizing |
| [trading/KELLY_OPTIMIZATION_GUIDE.md](trading/KELLY_OPTIMIZATION_GUIDE.md) | Advanced Kelly optimization |
| [trading/ALGO_TRADING_RISK_CONTROLS_GUIDE.md](trading/ALGO_TRADING_RISK_CONTROLS_GUIDE.md) | Risk controls |
| [trading/PROFESSIONAL_RISK_MANAGEMENT.md](trading/PROFESSIONAL_RISK_MANAGEMENT.md) | Professional risk features |
| [trading/HRP_INTEGRATION_GUIDE.md](trading/HRP_INTEGRATION_GUIDE.md) | Hierarchical Risk Parity |

### Signals & Microstructure
| Document | Purpose |
|----------|---------|
| [trading/UNIFIED_SIGNALS_INTEGRATION.md](trading/UNIFIED_SIGNALS_INTEGRATION.md) | Signal integration |
| [trading/MICROSTRUCTURE_QUICKSTART.md](trading/MICROSTRUCTURE_QUICKSTART.md) | Market microstructure |
| [trading/CROSS_PLATFORM_ARBITRAGE_GUIDE.md](trading/CROSS_PLATFORM_ARBITRAGE_GUIDE.md) | Arbitrage guide |

## Data Pipelines

| Document | Purpose |
|----------|---------|
| [data/POLYMARKET_API_GUIDE.md](data/POLYMARKET_API_GUIDE.md) | Polymarket integration |
| [data/HISTORICAL_DATA.md](data/HISTORICAL_DATA.md) | Historical data overview |
| [data/HISTORICAL_DATA_ACCESS_GUIDE.md](data/HISTORICAL_DATA_ACCESS_GUIDE.md) | Accessing historical data |
| [data/ORDERBOOK_COLLECTION_GUIDE.md](data/ORDERBOOK_COLLECTION_GUIDE.md) | Orderbook data |
| [data/EXTERNAL_SERVICES.md](data/EXTERNAL_SERVICES.md) | External services |
| [data/RATE_LIMITING.md](data/RATE_LIMITING.md) | Rate limiting |

## Agent System

| Document | Purpose |
|----------|---------|
| [agents/AUTONOMOUS_AGENTS_FAQ.md](agents/AUTONOMOUS_AGENTS_FAQ.md) | How trading agents work |
| [agents/AGENT_DEPLOYMENT_STATUS.md](agents/AGENT_DEPLOYMENT_STATUS.md) | Current agent status |
| [agents/AGENT_HANDOFF.md](agents/AGENT_HANDOFF.md) | Agent coordination |
| [agents/AGENT_COMPETITION_SETUP.md](agents/AGENT_COMPETITION_SETUP.md) | Competition framework |
| [agents/AGENT_BACKTEST_TROUBLESHOOTING.md](agents/AGENT_BACKTEST_TROUBLESHOOTING.md) | Debugging agent backtests |

Agent-specific guides: `agents/AGENT_XX_*.md`

## Operations & Deployment

| Document | Purpose |
|----------|---------|
| [operations/DEPLOYMENT_RUNBOOK.md](operations/DEPLOYMENT_RUNBOOK.md) | Production deployment |
| [operations/OPERATIONAL_RUNBOOKS.md](operations/OPERATIONAL_RUNBOOKS.md) | Day-to-day operations |
| [operations/INCIDENT_RESPONSE_PLAYBOOK.md](operations/INCIDENT_RESPONSE_PLAYBOOK.md) | Incident response |
| [operations/RAILWAY_OPERATIONS.md](operations/RAILWAY_OPERATIONS.md) | Railway operations |
| [operations/LIVE_DEPLOYMENT_CHECKLIST.md](operations/LIVE_DEPLOYMENT_CHECKLIST.md) | Go-live checklist |
| [operations/PAPER_TRADING_DEPLOYMENT.md](operations/PAPER_TRADING_DEPLOYMENT.md) | Paper trading setup |
| [operations/BACKTEST_CLI_USAGE.md](operations/BACKTEST_CLI_USAGE.md) | Backtest CLI |
| [operations/ALERT_TUNING_GUIDE.md](operations/ALERT_TUNING_GUIDE.md) | Alert configuration |

Subdirectories: [runbooks/](operations/runbooks/) | [deployment/](operations/deployment/) | [production/](operations/production/) | [monitoring/](operations/monitoring/)

## Strategy Prompts

[agent_prompts/](agent_prompts/) — Agent strategy prompts and implementation guides.
