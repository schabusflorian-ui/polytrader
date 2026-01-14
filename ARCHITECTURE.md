# Architecture Decisions

## ADR-001: Async-First Design
**Decision:** Use AsyncIO throughout for all I/O operations.
**Rationale:** Prediction markets require real-time data feeds and order management. Async allows efficient handling of multiple markets and exchanges simultaneously.

## ADR-002: Exchange Protocol Pattern
**Decision:** Define abstract `Exchange` protocol that all exchange adapters implement.
**Rationale:** Enables easy addition of new exchanges, consistent testing via paper trading, and strategy portability across exchanges.

## ADR-003: Pydantic for Domain Models
**Decision:** Use Pydantic v2 for all domain models.
**Rationale:** Provides validation, serialization, and type safety. Essential for financial data integrity.

## ADR-004: SQLite → TimescaleDB Migration Path
**Decision:** Start with SQLite for development, design schema for TimescaleDB migration.
**Rationale:** SQLite allows local development without infrastructure. TimescaleDB provides time-series optimizations for production.

## ADR-005: Event-Driven Strategy Pattern
**Decision:** Strategies emit signals in response to market events rather than polling.
**Rationale:** More efficient, testable, and closer to real trading behavior.

## ADR-006: Risk Manager as Gateway
**Decision:** All orders must pass through RiskManager before exchange submission.
**Rationale:** Centralized risk control prevents accidental large positions, enforces limits.

## Component Interactions
```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  DataFeed   │────▶│  Strategy   │────▶│   Signal    │
└─────────────┘     └─────────────┘     └──────┬──────┘
                                               │
                                               ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Exchange   │◀────│ RiskManager │◀────│ Orchestrator│
└─────────────┘     └─────────────┘     └─────────────┘
       │
       ▼
┌─────────────┐
│  DataLayer  │
└─────────────┘
```

## Data Flow
1. DataFeed streams market data to subscribed strategies
2. Strategy analyzes data and emits Signal when conditions met
3. Orchestrator receives Signal and creates Order
4. RiskManager validates Order against limits and positions
5. Exchange executes validated Order
6. DataLayer persists all trades and positions
