# Module Boundaries & Dependencies

This document defines clear module boundaries, dependencies, and integration points in the Polytrader system.

## Module Structure

```
polytrader/
├── core/              # Core domain models, types, utilities
├── data/              # Data ingestion and storage
│   ├── ingestion/     # Data ingestion services
│   ├── polymarket/    # Polymarket API clients
│   └── storage/       # Database and repositories
├── signals/           # Signal generation and strategies
│   └── polymarket/    # Polymarket-specific signals
├── risk/              # Risk management
│   └── polymarket/    # Polymarket-specific risk
│       └── kelly/     # Kelly bet sizing engine
├── execution/         # Order execution
│   └── polymarket/    # Polymarket execution
├── backtest/          # Backtesting engine
├── api/               # REST API layer
└── observability/     # Monitoring and observability
```

## Module Dependency Graph

```mermaid
graph TB
    subgraph Core["Core Domain"]
        Models[Models<br/>Types<br/>Exceptions]
        Config[Configuration<br/>Logging<br/>Retry]
    end
    
    subgraph Data["Data Layer"]
        Ingestion[Ingestion Services]
        Clients[API Clients]
        Storage[Database<br/>Repositories]
    end
    
    subgraph Signals["Signals Layer"]
        Engine[Signal Engine]
        Strategies[Strategies]
        Planner[Trade Planner]
    end
    
    subgraph Risk["Risk Layer"]
        RiskMgr[Risk Manager]
        Kelly[Kelly Engine]
    end
    
    subgraph Execution["Execution Layer"]
        ExecService[Execution Service]
        Paper[Paper Trading]
    end
    
    subgraph API["API Layer"]
        Routes[API Routes]
    end
    
    subgraph Observability["Observability"]
        Alerts[Alerts]
        Tracing[Tracing]
    end
    
    Models --> Config
    Ingestion --> Clients
    Ingestion --> Storage
    Storage --> Models
    Clients --> Config
    
    Engine --> Storage
    Engine --> Strategies
    Strategies --> Models
    Planner --> Engine
    Planner --> Storage
    
    RiskMgr --> Storage
    RiskMgr --> Models
    Kelly --> RiskMgr
    Kelly --> Models
    
    Planner --> RiskMgr
    ExecService --> Storage
    ExecService --> Models
    ExecService --> Clients
    Paper --> Storage
    
    Routes --> Models
    Routes --> Storage
    Routes --> Observability
    
    Observability --> Config
```

## Module Boundaries

### Core Domain (`core/`)

**Purpose**: Foundation layer with domain models, types, and shared utilities.

**Owns**:
- Domain models (Order, Position, Trade, Signal, Market, Outcome)
- Type definitions (enums, type aliases)
- Exception hierarchy
- Configuration management
- Logging infrastructure
- Retry logic
- Circuit breakers
- Feature flags

**Exposes**:
- Pydantic models for validation
- Type system for type safety
- Configuration via `Settings` class
- Logging via `get_logger()`
- Retry decorators
- Exception classes

**Does NOT**:
- Know about database implementation
- Know about API clients
- Know about trading logic
- Have external dependencies (except standard library, pydantic)

**Dependencies**: None (foundation layer)

---

### Data Layer (`data/`)

**Purpose**: Data ingestion, storage, and retrieval.

#### Data Ingestion (`data/ingestion/`)

**Owns**:
- Market discovery workflows
- Price/orderbook ingestion
- Real-time WebSocket ingestion
- Historical data backfilling

**Exposes**:
- `MarketDiscoveryService`
- `PriceIngestionService`
- `OrderbookIngestionService`
- `RealtimeIngestionService`
- `BackfillService`

**Dependencies**:
- `core/` (models, config, logging)
- `data/polymarket/` (API clients)
- `data/storage/` (repositories)

#### API Clients (`data/polymarket/`)

**Owns**:
- Polymarket API client implementations
- API request/response handling
- Authentication logic

**Exposes**:
- `GammaClient` (market discovery)
- `CLOBClient` (trading, prices)
- `DataClient` (user data)
- `WebSocketClient` (real-time streams)

**Dependencies**:
- `core/` (config, logging, exceptions, retry)

#### Storage (`data/storage/`)

**Owns**:
- Database connection management
- SQLAlchemy ORM models
- Repository implementations
- Database migrations

**Exposes**:
- `Database` class
- Repository classes (MarketRepository, etc.)
- ORM models

**Dependencies**:
- `core/` (models, config, logging)
- SQLAlchemy, PostgreSQL driver

---

### Signals Layer (`signals/polymarket/`)

**Purpose**: Generate trading signals from market data.

**Owns**:
- Signal generation logic
- Strategy framework
- Market filtering
- Signal aggregation
- Trade planning orchestration

**Exposes**:
- `SignalEngine` (parallel signal generation)
- `PolymarketSignalGenerator` (legacy)
- `MarketFilter` (market selection)
- `TradePlanner` (orchestration)
- `BaseStrategy` (strategy interface)
- Strategy implementations

**Dependencies**:
- `core/` (models, types, exceptions)
- `data/storage/` (repositories for market data)
- `risk/polymarket/` (for risk validation)

**Does NOT**:
- Execute trades directly
- Manage positions
- Know about broker APIs

---

### Risk Layer (`risk/polymarket/`)

**Purpose**: Risk management, position sizing, exposure limits.

**Owns**:
- Risk validation logic
- Position sizing algorithms
- Exposure calculations
- Kelly bet sizing engine
- Probability calibration
- Tail risk management

**Exposes**:
- `PolymarketRiskManager` (risk validation, position sizing)
- `KellyBetSizingEngine` (optimal bet sizing)
- `EdgeCalculator` (true edge calculation)
- `ProbabilityCalibrator` (probability calibration)

**Dependencies**:
- `core/` (models, types, exceptions)
- `data/storage/` (repositories for positions, trades)
- `signals/polymarket/` (for strategy performance tracking)

**Does NOT**:
- Generate signals
- Execute orders
- Know about broker APIs

---

### Execution Layer (`execution/polymarket/`)

**Purpose**: Execute trades, manage orders, monitor resolutions.

**Owns**:
- Order execution logic
- Order state management
- Trade recording
- Position updates
- Resolution monitoring
- Paper trading simulation

**Exposes**:
- `PolymarketExecutionService` (order execution)
- `PaperExecutionService` (simulated execution)
- `ResolutionMonitor` (market resolution tracking)
- `OrderStateMachine` (order lifecycle)

**Dependencies**:
- `core/` (models, types, exceptions)
- `data/storage/` (repositories)
- `data/polymarket/` (CLOB client for live trading)
- `risk/polymarket/` (for risk validation)

**Does NOT**:
- Generate signals
- Calculate position sizes
- Know about strategies

---

### Backtest Layer (`backtest/`)

**Purpose**: Historical simulation and strategy validation.

**Owns**:
- Backtest engine
- Simulation logic
- Performance reporting
- Parameter optimization
- Walk-forward analysis

**Exposes**:
- `BacktestEngine` (main backtest engine)
- `Simulator` (trade simulation)
- Optimization tools
- Reporting tools

**Dependencies**:
- `core/` (models, types)
- `data/storage/` (historical data)
- `signals/polymarket/` (strategies to test)
- `risk/polymarket/` (risk management)
- `execution/polymarket/` (execution simulation)

---

### API Layer (`api/`)

**Purpose**: REST API for external access and monitoring.

**Owns**:
- FastAPI application
- API routes
- Request/response models
- Authentication (when implemented)

**Exposes**:
- REST endpoints for:
  - Market data
  - Strategies
  - Performance metrics
  - Alerts
  - Testing

**Dependencies**:
- `core/` (models, config)
- `data/storage/` (repositories)
- `observability/` (tracing, metrics)
- FastAPI, Uvicorn

---

### Observability Layer (`observability/`)

**Purpose**: Monitoring, alerting, and tracing.

**Owns**:
- Alert system
- OpenTelemetry tracing
- Metrics collection
- Middleware

**Exposes**:
- `Alert` system
- Tracing instrumentation
- Metrics export
- Observability middleware

**Dependencies**:
- `core/` (config, logging)
- OpenTelemetry libraries

---

## Dependency Rules

### Allowed Dependencies

1. **Core → None**: Core domain has no dependencies
2. **Data → Core**: Data layer depends on core
3. **Signals → Core, Data**: Signals depend on core and data
4. **Risk → Core, Data, Signals**: Risk depends on core, data, and signals (for performance tracking)
5. **Execution → Core, Data, Risk**: Execution depends on core, data, and risk
6. **Backtest → Core, Data, Signals, Risk, Execution**: Backtest depends on all
7. **API → Core, Data, Observability**: API depends on core, data, and observability
8. **Observability → Core**: Observability depends on core

### Forbidden Dependencies

1. **Core → Any**: Core must not depend on other modules
2. **Data → Signals/Risk/Execution**: Data layer must not know about trading logic
3. **Signals → Execution**: Signals must not directly execute trades
4. **Risk → Execution**: Risk must not execute trades directly

---

## Integration Points

### 1. Data → Signals

**Interface**: Repositories provide market data
```python
# Signals layer uses repositories
market_repo = MarketRepository(session)
markets = market_repo.list_open(limit=100)
```

### 2. Signals → Risk

**Interface**: Signals pass through risk validation
```python
# Trade planner orchestrates
orders = planner.plan_trades(...)  # Signals → Risk → Orders
```

### 3. Risk → Execution

**Interface**: Risk-validated orders go to execution
```python
# Execution service receives validated orders
execution_service.execute_order(order, market)
```

### 4. Execution → Data

**Interface**: Execution records trades/positions
```python
# Execution service uses repositories
trade_repo.create(trade)
position_repo.create_or_update(position)
```

---

## Coupling Analysis

### Tight Coupling (Needs Attention)

1. **TradePlanner → Multiple Layers**: Orchestrates signals, risk, execution
   - **Status**: Acceptable (orchestrator pattern)
   - **Action**: Keep as is, it's the intended design

2. **SignalEngine → Database**: Direct database access
   - **Status**: Acceptable (uses repositories)
   - **Action**: No change needed

### Loose Coupling (Good)

1. **API Clients → Core**: Only depends on core
2. **Repositories → Core**: Only depends on core models
3. **Strategies → Base Strategy**: Depend on abstraction

---

## Module Size Guidelines

| Module | Current Size | Target | Status |
|--------|-------------|--------|--------|
| `core/` | ~10 files | <20 files | ✅ OK |
| `data/` | ~20 files | <30 files | ✅ OK |
| `signals/` | ~25 files | <35 files | ✅ OK |
| `risk/` | ~20 files | <30 files | ✅ OK |
| `execution/` | ~5 files | <15 files | ✅ OK |
| `backtest/` | ~10 files | <20 files | ✅ OK |
| `api/` | ~10 files | <20 files | ✅ OK |
| `observability/` | ~5 files | <15 files | ✅ OK |

**Large Files** (>500 lines):
- `repositories.py` (1257 lines) - ⚠️ Consider splitting
- `kelly/engine.py` (633 lines) - ⚠️ Consider splitting
- `signal_to_order.py` (686 lines) - ⚠️ Consider splitting
- `backtest/engine.py` (759 lines) - ⚠️ Consider splitting

---

## Refactoring Recommendations

### High Priority

1. **Split `repositories.py`**: Break into separate files per domain
   - `market_repository.py`
   - `order_repository.py`
   - `position_repository.py`
   - etc.

2. **Split `kelly/engine.py`**: Extract sub-components
   - Keep engine as orchestrator
   - Move complex logic to separate modules

### Medium Priority

3. **Split `signal_to_order.py`**: Extract conversion logic
4. **Split `backtest/engine.py`**: Separate simulation from orchestration

---

*Last updated: 2025-01-16*
