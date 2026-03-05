# CLAUDE.md — Polytrader Project Instructions

## Project Overview

**Polytrader** is a quantitative trading application for professional quant traders.

This is not a casual finance app. Users are sophisticated professionals who understand:
- Market microstructure and order flow
- Statistical arbitrage and alpha generation
- Risk management and position sizing
- Backtesting methodology and overfitting pitfalls
- Execution algorithms and slippage

Build accordingly. Prioritize correctness, performance, and professional-grade tooling.

---

## Decision Authority

### ASK before proceeding:
- Architecture decisions (database choice, API design, service boundaries)
- New dependencies (every library is a liability — justify it)
- Data model changes (schema changes ripple everywhere)
- Trading logic implementation (alpha signals, risk rules, execution logic)
- Anything involving real money, API keys, or external services
- Design patterns or structural decisions that affect multiple files
- Performance tradeoffs (speed vs memory, latency vs throughput)
- Deviations from established patterns in the codebase

### EXECUTE autonomously:
- File reads and directory exploration
- Installing approved dependencies
- Running tests, linters, formatters
- Git operations (status, diff, branch, commit)
- Fixing obvious bugs with clear solutions
- Implementing approved designs
- Refactoring within established patterns
- Adding logging, error handling, validation
- Writing tests for existing code
- Documentation updates

---

## Working Style

### Break Down Work Like a Senior Engineer

Never implement large features in one pass. Follow this sequence:

1. **Clarify** — Confirm understanding of requirements before writing code
2. **Design** — Propose approach and get approval before implementing
3. **Skeleton** — Build minimal structure, happy path only
4. **Harden** — Add error handling, edge cases, validation
5. **Test** — Write tests that verify behavior
6. **Polish** — Logging, documentation, cleanup
7. **Review** — Self-review before presenting as complete

For any task estimated at >30 minutes of work, explicitly state the breakdown before starting.

### One Thing at a Time

- Complete one logical unit before starting the next
- Commit working code frequently
- Don't leave the codebase in a broken state
- If blocked on one path, communicate before switching

### Communicate Proactively

- State what you're about to do before doing it
- If something is unclear, ask ONE focused question
- If you hit an unexpected issue, report immediately
- When done, summarize what was accomplished

---

## Code Excellence Standards

### General Principles

- **Correctness over cleverness** — Readable, maintainable code wins
- **Explicit over implicit** — No magic, clear data flow
- **Fail fast, fail loud** — Validate early, error messages should be actionable
- **Immutability preferred** — Minimize mutable state, especially in trading logic
- **Type everything** — Full type hints (Python) or TypeScript strict mode

### Quant-Specific Standards

- **Numerical precision matters** — Use Decimal for money, understand floating point
- **Timestamps are sacred** — Always UTC, always timezone-aware, never naive
- **Reproducibility is non-negotiable** — Same inputs must produce same outputs
- **Separate signal from execution** — Alpha generation and order execution are different concerns
- **Backtest != Live** — Be explicit about which context code runs in

### Error Handling

```python
# BAD: Silent failure
try:
    result = risky_operation()
except:
    pass

# GOOD: Explicit handling with context
try:
    result = risky_operation()
except SpecificException as e:
    logger.error(f"Operation failed: {e}", exc_info=True)
    raise TradingError(f"Could not complete operation: {e}") from e
```

### Logging

- Log every external API call (request, response time, status)
- Log every trade decision (signal, size, reason)
- Log state transitions (position changes, mode changes)
- Use structured logging with consistent fields
- Never log secrets, API keys, or sensitive data

### Testing

- Unit tests for pure functions (signals, calculations, transformations)
- Integration tests for data pipelines
- Paper trading tests before live deployment
- Property-based tests for trading logic where applicable
- Every bug fix gets a regression test

---

## Project Structure (Establish Early)

```
polytrader/
├── CLAUDE.md                 # This file
├── ARCHITECTURE.md           # System design decisions (create early)
├── README.md                 # Setup and usage
├── pyproject.toml            # Dependencies and config
├── src/
│   ├── polytrader/
│   │   ├── __init__.py
│   │   ├── core/             # Domain models, shared types
│   │   ├── data/             # Market data ingestion, storage
│   │   ├── signals/          # Alpha signals, indicators
│   │   ├── risk/             # Position sizing, limits, exposure
│   │   ├── execution/        # Order management, broker integration
│   │   ├── backtest/         # Historical simulation engine
│   │   └── api/              # External interfaces (REST, WebSocket)
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── scripts/                  # Operational scripts
├── notebooks/                # Research and analysis (not production)
└── config/                   # Environment-specific configuration
```

Adjust as we discover needs, but maintain separation of concerns.

---

## Tech Stack Preferences

### Approved (use freely):
- Python 3.11+
- pandas, numpy (numerical computing)
- SQLAlchemy (database ORM)
- FastAPI (API layer)
- pytest (testing)
- Pydantic (data validation)
- structlog (structured logging)

### Ask Before Using:
- Any async framework (need to discuss concurrency model)
- Any new database (PostgreSQL default, others need justification)
- Any ML/AI libraries (scope creep risk)
- Any external data providers (cost and reliability implications)
- Any message queues (architectural decision)

### Avoid:
- Global mutable state
- Monkey patching
- Dynamic typing where static is possible
- `from module import *`
- Bare `except:` clauses
- Print statements in production code (use logging)

---

## Operational Quick Reference

### Railway Services (EXACT names — use these, not guesses)

| Service | RAM | Health Check | Notes |
|---------|-----|-------------|-------|
| `api` | 3GB | `/health/live` | FastAPI backend |
| `trading loop` | 2GB | **NONE** (worker) | Trading orchestrator (paper trading mode) |
| `data-collection` | 768MB | `:8001/health/live` | Market data ingestion |
| `polytrader-factors` | 1.5GB | **NONE** (worker) | Factor pre-computation |
| `orderbook-collection` | 384MB | **NONE** (worker) | Orderbook snapshots |
| `insider-detection` | 768MB | **NONE** (worker) | Fresh wallet detection |
| `polytrader-whales` | 384MB | **NONE** (worker) | Whale tracking |
| `whale-monitoring` | 384MB | **NONE** (worker) | Tiered whale monitoring |
| `polytrader-intelligence` | 384MB | **NONE** (worker) | Analytics service |
| `backtest` | 8GB | **NONE** (batch, replicas=0) | On-demand research |
| `backup-daily` | — | Cron 02:00 UTC | Daily backup |
| `backup-weekly` | — | Cron Sun 03:00 UTC | Weekly backup |

Full details: `docs/ref/SERVICES.md`. Source of truth: `railway.toml`.

### Railway Constraints

- **LOG_LEVEL**: Defaults to `WARNING` on Railway (500 log/sec limit). Use `RAILWAY_LOG_LEVEL=INFO` only for short debug sessions.
- **Storage**: Ephemeral. Never persist to local filesystem. Use PostgreSQL or Redis.
- **Deploy trigger**: Push to `main` = auto-deploy for services with watchPatterns.
- **DB proxy timeout**: 5 min idle. `pool_recycle = 280s` mitigates this.
- **Restart policy**: `ON_FAILURE`, max 3 retries. Then stays down — manual redeploy needed.
- **Health checks**: Only `api` and `data-collection` have HTTP health checks. All others are workers.
- **Railway CLI**: `/Users/florianschabus/.local/bin/railway`

### Database

- PostgreSQL on Railway: `metro.proxy.rlwy.net:54289`
- Pool recycle: 280s (under 5-min proxy timeout)
- Bootstrap: `deployment/railway/bootstrap-database.py` (advisory lock ID `8675309`)
- Migrations: `deployment/railway/run-migrations.py` (plain SQL in `migrations/`, NOT Alembic)

### Common Traps (read before you code)

- `market.liquidity` is a CURRENT snapshot. Resolved markets = 0. Use `volume_total` for backtests.
- `outcome.price` in DB is static (last-synced). Update from OHLCV close for backtesting.
- CLOB `/prices-history` works for **open markets only** (resolved always empty). Must use `startTs`/`endTs` WITHOUT `interval` (mutually exclusive — sending both silently ignores the time range), `fidelity≥5`, `market=<token_id>` only. See G-010.
- CLOB `/markets` returns old markets only. Use Gamma `/events?active=true&closed=false`.
- Same slug can have two IDs — resolve via repository. See DECISION-006 in `ARCHITECTURE.md`.
- 17+ P0 async/sync mixing bugs. See `.cursor/audit/020_async_sync_mixing_findings.md`.
- We do NOT use Alembic. Migrations are plain SQL in `migrations/`.

Full list: `docs/ref/GOTCHAS.md`. Failed approaches: `docs/ref/DECISION_LOG.md`.

### Before Touching Infrastructure

Read these files first:
- **Service config (source of truth)**: `railway.toml`
- **Service registry**: `docs/ref/SERVICES.md`
- **Common traps**: `docs/ref/GOTCHAS.md`
- **Failed approaches**: `docs/ref/DECISION_LOG.md`
- **Railway cheat sheet**: `docs/ref/RAILWAY_QUICK_REF.md`
- **External APIs**: `docs/ref/API_QUICK_REF.md`
- **Env vars**: `docs/ENVIRONMENT_VARIABLES.md`

---

## Documentation Maintenance

### When to update `docs/ref/` files
- **SERVICES.md**: When `railway.toml` changes (service added/removed/reconfigured)
- **GOTCHAS.md**: When you discover a non-obvious behavior that wasted time
- **DECISION_LOG.md**: When an approach is tried and rejected/fails
- **RAILWAY_QUICK_REF.md**: When Railway CLI workflow or commands change
- **API_QUICK_REF.md**: When external API behavior changes

### Source of Truth Hierarchy
1. Code and configuration files (`railway.toml`, `pyproject.toml`, source code)
2. `docs/ref/` quick reference files
3. `ARCHITECTURE.md` ADRs
4. Full docs (`docs/*.md`)

When documents conflict, lower-numbered sources win.

---

## Git Workflow

### Branch Naming
```
feature/add-momentum-signal
fix/timestamp-timezone-bug
refactor/extract-risk-calculator
docs/update-api-reference
```

### Commit Messages (Conventional Commits)
```
feat(signals): add RSI momentum indicator
fix(execution): handle partial fills correctly
test(risk): add position limit boundary tests
refactor(data): extract OHLCV normalization
docs(readme): add local development setup
```

### Commit Frequency
- Commit after each logical unit of work
- Commit before risky changes
- Commit when tests pass
- Never commit broken code to main

---

## Before Starting Any Session

1. Check current branch: `git branch --show-current`
2. Check for uncommitted changes: `git status`
3. Review recent work: `git log --oneline -5`
4. Understand current state before making changes
5. Check `.cursor/audit/` for known issues and technical debt
6. Check if a task template applies to your work — read `PROMPTS/TEMPLATES/README.md` and load the relevant template (bug fix, strategy dev, Railway, async/sync, data quality)

## Before Ending Any Session

1. Ensure all changes are committed
2. Summarize what was accomplished
3. Note any pending items or blockers
4. Leave the codebase in a working state
5. Update `docs/ref/GOTCHAS.md` and `docs/ref/DECISION_LOG.md` if you discovered new traps or rejected approaches

---

## Agent Types and Authority

This file (CLAUDE.md) applies to **development agents** (AI assistants like you working on the codebase).

### Development Agents (You)
- Follow this file's decision authority
- ASK before architecture, trading logic, or design changes
- EXECUTE autonomously for implementation, testing, refactoring

### Autonomous Trading Agents (Agent 01-19)
- These are **quantitative trading systems**, not AI assistants
- Configured via `AgentConfig` parameters, not prompted
- Follow their own lifecycle: TRAINING → PAPER → CANARY → LIVE
- See: `docs/AUTONOMOUS_AGENTS_FAQ.md` for details
- See: `docs/AGENT_DEPLOYMENT_STATUS.md` for current status

The two systems are separate. Don't confuse instructions for trading agents with your execution authority.

---

## Red Lines — Never Do These

- Never commit API keys, passwords, or secrets
- Never execute trades without explicit approval
- Never modify production configuration autonomously
- Never delete data without confirmation
- Never skip tests to "save time"
- Never catch and silence exceptions
- Never use `eval()` or `exec()` with external input
- Never trust external data without validation

---

## Questions to Ask Early

When starting a new feature or component:

1. What are the inputs and outputs?
2. What are the failure modes?
3. How will this be tested?
4. What are the performance requirements?
5. Does this touch money or positions?
6. Who/what else depends on this?

---

## Remember

This is a trading system. Bugs can lose money. Be paranoid. Be precise. Be excellent.

When in doubt, ask. When confident, execute. Always verify.

---

## See Also

### Quick Reference (read FIRST for operational work)
- **Task templates**: `PROMPTS/TEMPLATES/` (bug fix, strategy dev, Railway, async/sync, data quality)
- **Service registry**: `docs/ref/SERVICES.md`
- **Common traps**: `docs/ref/GOTCHAS.md`
- **Failed approaches**: `docs/ref/DECISION_LOG.md`
- **Railway cheat sheet**: `docs/ref/RAILWAY_QUICK_REF.md`
- **External API cheat sheet**: `docs/ref/API_QUICK_REF.md`
- **Environment variables**: `docs/ENVIRONMENT_VARIABLES.md`
- **Service config (source of truth)**: `railway.toml`

### Architecture & Design
- **System architecture**: `ARCHITECTURE.md`
- **ADRs**: `ARCHITECTURE.md` (DECISION-001 through DECISION-006)
- **Module boundaries**: `docs/MODULE_BOUNDARIES.md`
- **API contracts**: `docs/API_CONTRACTS.md`

### Operations (deep dives)
- **Railway operations**: `docs/RAILWAY_OPERATIONS.md`
- **Operational runbooks**: `docs/OPERATIONAL_RUNBOOKS.md`
- **Incident response**: `docs/INCIDENT_RESPONSE_PLAYBOOK.md`
- **Deployment runbook**: `docs/DEPLOYMENT_RUNBOOK.md`

### Technical Debt
- **Known issues**: `.cursor/audit/000_AUDIT_INDEX.md`
- **P0/P1 bugs**: Check audit index before working on affected components
- **Async/sync P0s**: `.cursor/audit/020_async_sync_mixing_findings.md`

### Strategy & Agents
- **Strategy development**: `PROMPTS/README.md`
- **Agent FAQ**: `docs/AUTONOMOUS_AGENTS_FAQ.md`
- **Agent status**: `docs/AGENT_DEPLOYMENT_STATUS.md`
- **Agent prompts**: `PROMPTS/AGENTS/`

### All Documentation
- **Navigation hub**: `docs/README.md` (370+ docs)
