# GAPS.md — Implementation Gaps and Next Steps

> This document tracks what still needs to be implemented or decided before the system is functional.

---

## Critical Gaps (Block Implementation)

### 1. Database Decision & Schema
**Status:** ⚠️ **BLOCKER**

- [ ] Make architectural decision on database (PostgreSQL, TimescaleDB, QuestDB, SQLite)
- [ ] Design core schema:
  - [ ] Market data tables (OHLCV bars)
  - [ ] Positions table
  - [ ] Orders table
  - [ ] Trades/executions table
  - [ ] Signals table
  - [ ] System state/configuration tables
- [ ] Set up database migrations (Alembic)
- [ ] Create initial migration
- [ ] Document schema in ARCHITECTURE.md

**Action:** Review ARCHITECTURE.md DECISION-001 and make decision.

---

### 2. Core Domain Models
**Status:** ⚠️ **BLOCKER**

Need to implement base models in `src/polytrader/core/`:

- [ ] `models.py` — Core domain models:
  - [ ] `OHLCVBar` — Price bar model
  - [ ] `Order` — Order model (status, side, type, etc.)
  - [ ] `Position` — Position model
  - [ ] `Trade` — Execution/fill model
  - [ ] `Signal` — Trading signal model
  - [ ] `Account` — Account/equity model
- [ ] `types.py` — Type aliases and enums:
  - [ ] `OrderSide` (BUY, SELL)
  - [ ] `OrderType` (MARKET, LIMIT, etc.)
  - [ ] `OrderStatus` (PENDING, FILLED, CANCELLED, etc.)
  - [ ] `PositionDirection` (LONG, SHORT, FLAT)
- [ ] `exceptions.py` — Exception hierarchy:
  - [ ] `PolytraderError` (base)
  - [ ] `DataError`, `SignalError`, `RiskError`, `ExecutionError`

**Action:** Start with types and exceptions, then models.

---

### 3. Configuration Management
**Status:** ⚠️ **BLOCKER**

- [ ] Create `src/polytrader/core/config.py`:
  - [ ] `Settings` class using Pydantic Settings
  - [ ] Load from environment variables
  - [ ] Validation for required fields
  - [ ] Default values for development
- [ ] Create `.env.example` file (template for environment variables)
- [ ] Document configuration options

**Note:** `.env.example` creation was blocked — need to create manually or with proper permissions.

---

### 4. Logging Setup
**Status:** ⚠️ **BLOCKER**

- [ ] Create `src/polytrader/core/logging.py`:
  - [ ] Configure structlog
  - [ ] Set up structured logging format
  - [ ] Configure log levels from settings
  - [ ] Create logger factory function
- [ ] Initialize logging in main entry point

---

## High Priority (Needed Soon)

### 5. Async vs Sync Architecture Decision
**Status:** 🔴 **NEEDS DECISION**

- [ ] Review ARCHITECTURE.md DECISION-002
- [ ] Make decision on concurrency model
- [ ] Update dependencies in `pyproject.toml` if async chosen
- [ ] Set up async infrastructure if needed

---

### 6. Broker API Integration
**Status:** 🟡 **WAITING FOR API KEY**

- [ ] Identify which broker API to integrate with
- [ ] Create `src/polytrader/execution/broker.py`:
  - [ ] Abstract broker interface
  - [ ] Concrete implementation for chosen broker
  - [ ] Order submission
  - [ ] Order status queries
  - [ ] Position queries
  - [ ] Account balance queries
- [ ] Error handling for API failures
- [ ] Rate limiting
- [ ] Retry logic

**Note:** User is getting API key — can proceed with abstract interface first.

---

### 7. Data Ingestion Layer
**Status:** 🟡 **NEEDS DATA SOURCE**

- [ ] Create `src/polytrader/data/ingestion.py`:
  - [ ] Data source abstraction
  - [ ] Normalization logic
  - [ ] Data quality checks
- [ ] Create `src/polytrader/data/storage.py`:
  - [ ] Database write operations
  - [ ] Batch inserts for performance
  - [ ] Data deduplication
- [ ] Create `src/polytrader/data/retrieval.py`:
  - [ ] Query interface for OHLCV data
  - [ ] Time range queries
  - [ ] Symbol filtering

---

### 8. Basic Signal Implementation
**Status:** 🟢 **CAN START**

- [ ] Create `src/polytrader/signals/base.py`:
  - [ ] `Signal` base class/interface
  - [ ] Signal output format
- [ ] Create `src/polytrader/signals/indicators.py`:
  - [ ] Simple moving average
  - [ ] RSI (Relative Strength Index)
  - [ ] MACD
  - [ ] (More as needed)
- [ ] Create `src/polytrader/signals/generator.py`:
  - [ ] Signal generation pipeline
  - [ ] Signal combination logic

---

## Medium Priority

### 9. Risk Management Layer
**Status:** 🟢 **CAN START**

- [ ] Create `src/polytrader/risk/calculator.py`:
  - [ ] Position size calculation
  - [ ] Risk per trade calculation
  - [ ] Portfolio risk metrics
- [ ] Create `src/polytrader/risk/limits.py`:
  - [ ] Position limit checks
  - [ ] Exposure limits
  - [ ] Drawdown limits
- [ ] Create `src/polytrader/risk/manager.py`:
  - [ ] Risk approval workflow
  - [ ] Risk rule evaluation

---

### 10. Backtest Engine
**Status:** 🟡 **NEEDS ARCHITECTURE DECISION**

- [ ] Review ARCHITECTURE.md DECISION-003
- [ ] Make decision on backtest approach
- [ ] Create `src/polytrader/backtest/engine.py`:
  - [ ] Event loop
  - [ ] Time progression
  - [ ] Signal evaluation
  - [ ] Order simulation
  - [ ] Fill simulation
- [ ] Create `src/polytrader/backtest/report.py`:
  - [ ] Performance metrics
  - [ ] Trade analysis
  - [ ] Report generation

---

### 11. API Layer
**Status:** 🟢 **CAN DEFER**

- [ ] Create `src/polytrader/api/main.py`:
  - [ ] FastAPI app setup
  - [ ] Health check endpoint
- [ ] Create `src/polytrader/api/routes/`:
  - [ ] Positions endpoint
  - [ ] Orders endpoint
  - [ ] Signals endpoint
  - [ ] Account endpoint
- [ ] WebSocket support (if needed)

---

## Testing Infrastructure

### 12. Test Setup
**Status:** 🟢 **CAN START**

- [ ] Create `tests/conftest.py`:
  - [ ] Pytest fixtures
  - [ ] Test database setup
  - [ ] Mock broker fixtures
  - [ ] Sample data fixtures
- [ ] Create first unit test as example
- [ ] Set up test database configuration

---

## Documentation Gaps

### 13. API Documentation
**Status:** 🟡 **DEFER**

- [ ] API endpoint documentation
- [ ] Request/response schemas
- [ ] Authentication documentation

### 14. Deployment Documentation
**Status:** 🟡 **DEFER**

- [ ] Deployment guide
- [ ] Production configuration
- [ ] Monitoring setup

---

## Nice to Have (Future)

- [ ] Data replay functionality
- [ ] Strategy configuration system
- [ ] Real-time dashboard
- [ ] Performance analytics
- [ ] Alert system
- [ ] Multi-asset support

---

## Immediate Next Steps (Priority Order)

1. ✅ **DONE:** Project structure created
2. ⏭️ **NEXT:** Make database decision (DECISION-001)
3. ⏭️ **NEXT:** Implement core domain models (types, exceptions, models)
4. ⏭️ **NEXT:** Set up configuration management
5. ⏭️ **NEXT:** Set up logging
6. ⏭️ **NEXT:** Create database schema and migrations
7. ⏭️ **NEXT:** Implement basic data layer (can work with mock data initially)
8. ⏭️ **NEXT:** Implement basic signal (e.g., simple moving average)
9. ⏭️ **NEXT:** Create abstract broker interface (waiting for API key for concrete implementation)

---

*Last updated: [Current Date]*
*Review and update as gaps are filled.*
