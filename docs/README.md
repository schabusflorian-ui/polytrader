# Polytrader Documentation

Quick navigation for the 370+ documents in this directory.

## Start Here

| Your Role | Start With |
|-----------|------------|
| **New to codebase** | [../CLAUDE.md](../CLAUDE.md) → [../ARCHITECTURE.md](../ARCHITECTURE.md) |
| **Strategy development** | [../PROMPTS/README.md](../PROMPTS/README.md) |
| **Infrastructure work** | [OPERATIONAL_RUNBOOKS.md](OPERATIONAL_RUNBOOKS.md) |
| **Fixing bugs** | [../.cursor/audit/000_AUDIT_INDEX.md](../.cursor/audit/000_AUDIT_INDEX.md) |

## Documentation by Category

### Deployment & Operations
- [LIVE_DEPLOYMENT_CHECKLIST.md](LIVE_DEPLOYMENT_CHECKLIST.md) - First live deployment workflow (PAPER -> CANARY -> LIVE)
- [RAILWAY_OPERATIONS.md](RAILWAY_OPERATIONS.md) - Railway-specific operational procedures
- [DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md) - Production deployment procedures
- [RAILWAY_DEPLOYMENT_STATUS.md](RAILWAY_DEPLOYMENT_STATUS.md) - Railway deployment specifics
- [OPERATIONAL_RUNBOOKS.md](OPERATIONAL_RUNBOOKS.md) - Day-to-day operations
- [INCIDENT_RESPONSE_PLAYBOOK.md](INCIDENT_RESPONSE_PLAYBOOK.md) - When things go wrong
- [PRE_GO_LIVE_CHECKLIST.md](PRE_GO_LIVE_CHECKLIST.md) - Before going live
- [DEPLOYMENT_OPTIONS.md](DEPLOYMENT_OPTIONS.md) - Deployment alternatives
- [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md) - Configuration reference

### Agent System
- [AUTONOMOUS_AGENTS_FAQ.md](AUTONOMOUS_AGENTS_FAQ.md) - How trading agents work
- [AGENT_DEPLOYMENT_STATUS.md](AGENT_DEPLOYMENT_STATUS.md) - Current agent status
- [AGENT_HANDOFF.md](AGENT_HANDOFF.md) - Agent coordination
- [AGENT_COMPETITION_SETUP.md](AGENT_COMPETITION_SETUP.md) - Agent competition framework
- [AGENT_BACKTEST_TROUBLESHOOTING.md](AGENT_BACKTEST_TROUBLESHOOTING.md) - Debugging agent backtests
- Agent-specific guides: `AGENT_XX_*.md` files (02, 04, 06, 07, 09)

### Strategy & Trading
- [STRATEGY_DEVELOPMENT.md](STRATEGY_DEVELOPMENT.md) - Building strategies
- [STRATEGY_RISK_CONTROL_GUIDE.md](STRATEGY_RISK_CONTROL_GUIDE.md) - Risk controls
- [STRATEGY_FRAMEWORK_API.md](STRATEGY_FRAMEWORK_API.md) - Strategy API reference
- [STRATEGY_QUICKSTART.md](STRATEGY_QUICKSTART.md) - Quick start guide
- [KELLY_BET_SIZING.md](KELLY_BET_SIZING.md) - Position sizing with Kelly criterion
- [KELLY_OPTIMIZATION_GUIDE.md](KELLY_OPTIMIZATION_GUIDE.md) - Advanced Kelly optimization
- [BIAS_PREVENTION_GUIDE.md](BIAS_PREVENTION_GUIDE.md) - Avoiding common pitfalls
- [FACTOR_BASED_STRATEGIES.md](FACTOR_BASED_STRATEGIES.md) - Factor-based approaches

### Risk Management
- [ALGO_TRADING_RISK_CONTROLS_GUIDE.md](ALGO_TRADING_RISK_CONTROLS_GUIDE.md) - Comprehensive risk controls
- [PROFESSIONAL_RISK_MANAGEMENT.md](PROFESSIONAL_RISK_MANAGEMENT.md) - Professional risk features
- [PROFESSIONAL_RISK_FEATURES.md](PROFESSIONAL_RISK_FEATURES.md) - Risk feature reference
- [RISK_API_QUICK_REFERENCE.md](RISK_API_QUICK_REFERENCE.md) - Risk API reference
- [RISK_CONTROLS_FOR_FUTURE_AGENTS.md](RISK_CONTROLS_FOR_FUTURE_AGENTS.md) - Agent risk guidelines

### Data & APIs
- [POLYMARKET_API_GUIDE.md](POLYMARKET_API_GUIDE.md) - Polymarket integration
- [DATA_COLLECTION_ARCHITECTURE.md](DATA_COLLECTION_ARCHITECTURE.md) - Data pipelines
- [HISTORICAL_DATA_ACCESS_GUIDE.md](HISTORICAL_DATA_ACCESS_GUIDE.md) - Historical data access
- [HISTORICAL_DATA.md](HISTORICAL_DATA.md) - Historical data overview
- [API_CONTRACTS.md](API_CONTRACTS.md) - Internal API contracts
- [API_HISTORICAL_DATA.md](API_HISTORICAL_DATA.md) - Historical data API
- [ORDERBOOK_COLLECTION_GUIDE.md](ORDERBOOK_COLLECTION_GUIDE.md) - Order book data collection
- [OHLCV_PROXY_INTEGRATION_GUIDE.md](OHLCV_PROXY_INTEGRATION_GUIDE.md) - OHLCV data integration

### Testing & Validation
- [BACKTEST_PREFLIGHT_CHECKLIST.md](BACKTEST_PREFLIGHT_CHECKLIST.md) - Before backtesting
- [BACKTEST_CLI_USAGE.md](BACKTEST_CLI_USAGE.md) - Backtest CLI reference
- [BACKTEST_PRODUCTION_READY.md](BACKTEST_PRODUCTION_READY.md) - Production backtest setup
- [PAPER_TRADING_DEPLOYMENT.md](PAPER_TRADING_DEPLOYMENT.md) - Paper trading setup
- [RESILIENCE_TEST_REPORT.md](RESILIENCE_TEST_REPORT.md) - System resilience testing

### Database & Infrastructure
- [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md) - Database setup
- [POSTGRESQL_INSTALL.md](POSTGRESQL_INSTALL.md) - PostgreSQL installation
- [DATABASE_PERFORMANCE.md](DATABASE_PERFORMANCE.md) - Performance tuning
- [REDIS_DEPLOYMENT.md](REDIS_DEPLOYMENT.md) - Cache setup
- [SCALABILITY.md](SCALABILITY.md) - Scaling considerations

### Architecture & Design
- [ARCHITECTURE_DIAGRAMS.md](ARCHITECTURE_DIAGRAMS.md) - System diagrams
- [ARCHITECTURE_QA.md](ARCHITECTURE_QA.md) - Architecture Q&A
- [CODE_ORGANIZATION.md](CODE_ORGANIZATION.md) - Code structure
- [DESIGN_PATTERNS.md](DESIGN_PATTERNS.md) - Design patterns used
- [MODULE_BOUNDARIES.md](MODULE_BOUNDARIES.md) - Module organization
- [INTEGRATION_MAP.md](INTEGRATION_MAP.md) - Integration overview
- [STATELESS_DESIGN_VERIFICATION.md](STATELESS_DESIGN_VERIFICATION.md) - Stateless design

### Developer Guides
- [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) - Developer onboarding
- [ERROR_HANDLING.md](ERROR_HANDLING.md) - Error handling patterns
- [INTEGRATION_GUIDES.md](INTEGRATION_GUIDES.md) - Integration guides
- [USAGE_GUIDE.md](USAGE_GUIDE.md) - General usage guide
- [QUICK_START_PRODUCTION.md](QUICK_START_PRODUCTION.md) - Quick start for production

### Intelligence & Signals
- [INTELLIGENCE_SERVICE.md](INTELLIGENCE_SERVICE.md) - Intelligence service overview
- [INTELLIGENCE_API.md](INTELLIGENCE_API.md) - Intelligence API reference
- [UNIFIED_SIGNALS_INTEGRATION.md](UNIFIED_SIGNALS_INTEGRATION.md) - Signal integration
- [MARKET_METRICS_GUIDE.md](MARKET_METRICS_GUIDE.md) - Market metrics
- [MICROSTRUCTURE_QUICKSTART.md](MICROSTRUCTURE_QUICKSTART.md) - Market microstructure

### Cross-Platform & Arbitrage
- [CROSS_PLATFORM_ARBITRAGE_GUIDE.md](CROSS_PLATFORM_ARBITRAGE_GUIDE.md) - Arbitrage guide
- [CROSS_PLATFORM_ARBITRAGE_RESEARCH.md](CROSS_PLATFORM_ARBITRAGE_RESEARCH.md) - Arbitrage research
- [QUICKSTART_ARBITRAGE.md](QUICKSTART_ARBITRAGE.md) - Arbitrage quick start
- [ONE_SIDED_ARBITRAGE.md](ONE_SIDED_ARBITRAGE.md) - One-sided arbitrage
- [KALSHI_SIGNAL_STRATEGY.md](KALSHI_SIGNAL_STRATEGY.md) - Kalshi signal strategy

### Monitoring & Alerts
- [ALERT_TUNING_GUIDE.md](ALERT_TUNING_GUIDE.md) - Alert configuration
- [monitoring/ALERT_CONFIGURATION.md](monitoring/ALERT_CONFIGURATION.md) - Alert setup
- [monitoring/GRAFANA_DASHBOARDS.md](monitoring/GRAFANA_DASHBOARDS.md) - Grafana dashboards

## Subdirectories

### `deployment/`
Deployment guides, status reports, and Railway-specific documentation.
- [deployment/DEPLOYMENT_GUIDE.md](deployment/DEPLOYMENT_GUIDE.md)
- [deployment/DEPLOY_AND_VALIDATE_RAILWAY.md](deployment/DEPLOY_AND_VALIDATE_RAILWAY.md)
- [deployment/MONITORING_SETUP.md](deployment/MONITORING_SETUP.md)

### `testing/`
Test reports, stress test results, and validation summaries.
- [testing/TESTING_COMPLETION_REPORT.md](testing/TESTING_COMPLETION_REPORT.md)
- [testing/STRESS_TEST_RESULTS.md](testing/STRESS_TEST_RESULTS.md)
- [testing/INTEGRATION_TEST_RESULTS.md](testing/INTEGRATION_TEST_RESULTS.md)

### `fixes/`
Bug fix documentation and resolution summaries.
- [fixes/CRITICAL_BUGS_FIXED.md](fixes/CRITICAL_BUGS_FIXED.md)
- [fixes/PRODUCTION_FIXES_TODO.md](fixes/PRODUCTION_FIXES_TODO.md)
- [fixes/ALL_FIXES_COMPLETE.md](fixes/ALL_FIXES_COMPLETE.md)

### `production/`
Production readiness documentation and validation reports.
- [production/PRODUCTION_READINESS_AUDIT.md](production/PRODUCTION_READINESS_AUDIT.md)
- [production/READY_FOR_PRODUCTION.md](production/READY_FOR_PRODUCTION.md)
- [production/PAPER_TRADING_VALIDATION_GUIDE.md](production/PAPER_TRADING_VALIDATION_GUIDE.md)

### `runbooks/`
Operational runbooks for specific scenarios.
- [runbooks/01_MANUAL_AGENT_RETIREMENT.md](runbooks/01_MANUAL_AGENT_RETIREMENT.md)
- [runbooks/02_ROLLBACK_DEPLOYMENT.md](runbooks/02_ROLLBACK_DEPLOYMENT.md)
- [runbooks/03_CIRCUIT_BREAKER_RESPONSE.md](runbooks/03_CIRCUIT_BREAKER_RESPONSE.md)
- [runbooks/04_MANUAL_AGENT_PROMOTION.md](runbooks/04_MANUAL_AGENT_PROMOTION.md)

### `agent_prompts/`
Agent strategy prompts and implementation guides.
- [agent_prompts/README.md](agent_prompts/README.md)
- Strategy-specific agents: arbitrage, factor analysis, sentiment, value, etc.

### `monitoring/`
Monitoring setup and dashboard configuration.
- [monitoring/ALERT_CONFIGURATION.md](monitoring/ALERT_CONFIGURATION.md)
- [monitoring/GRAFANA_DASHBOARDS.md](monitoring/GRAFANA_DASHBOARDS.md)

### `learnings/`
Knowledge base and lessons learned from agent development.

### `archive/`
Historical documentation organized by type:
- `archive/status/` - Implementation status reports
- `archive/results/` - Analysis and test results
- `archive/implementation/` - Implementation details
- `archive/reviews/` - Review documents
- `archive/misc/` - Miscellaneous historical docs

## Finding Specific Topics

Use grep to search across all docs:
```bash
grep -r "topic" docs/
```

Or use glob patterns:
```bash
find docs/ -name "*KEYWORD*.md"
```

## Key Phase Documentation

### Implementation Phases
- Phase 1: [PHASE1_VALIDATION_REPORT.md](PHASE1_VALIDATION_REPORT.md)
- Phase 2: [PHASE2_COMPLETE_SUMMARY.md](PHASE2_COMPLETE_SUMMARY.md)
- Phase 3: [PHASE_3_COMPLETE.md](PHASE_3_COMPLETE.md)
- Phase 4: [PHASE_4_PRODUCTION_READINESS.md](PHASE_4_PRODUCTION_READINESS.md)

### Weekly Progress
- Week 1-2: [WEEK_1_2_FOUNDATION_COMPLETE.md](WEEK_1_2_FOUNDATION_COMPLETE.md)
- Week 2-3: [WEEK_2_3_AGENT_TOURNAMENT_COMPLETE.md](WEEK_2_3_AGENT_TOURNAMENT_COMPLETE.md)
- Week 3-4: [WEEK_3_4_TRADING_LOOP_DESIGN.md](WEEK_3_4_TRADING_LOOP_DESIGN.md)
- Week 5: [WEEK_5_COMPLETE.md](WEEK_5_COMPLETE.md)

## Contributing to Docs

When adding documentation:
1. Place in appropriate category subdirectory if it fits
2. Use clear, descriptive filenames with SCREAMING_SNAKE_CASE
3. Add to this index if it is a key reference document
4. Consider archiving superseded docs to `archive/`
