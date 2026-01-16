# ARCHITECTURE.md — Polytrader System Design

> This document captures architectural decisions and system design. Update it as the system evolves.

---

## System Overview

**Polytrader** is a quantitative trading platform for professional traders.

```
┌─────────────────────────────────────────────────────────────────┐
│                         POLYTRADER                               │
├─────────────┬─────────────┬─────────────┬─────────────┬─────────┤
│    DATA     │   SIGNALS   │    RISK     │  EXECUTION  │   API   │
│  Ingestion  │   Alpha     │  Position   │   Order     │  REST/  │
│  Storage    │  Generation │  Sizing     │  Management │   WS    │
│  Replay     │  Indicators │  Limits     │  Broker     │         │
└─────────────┴─────────────┴─────────────┴─────────────┴─────────┘
        │             │             │             │
        └─────────────┴──────┬──────┴─────────────┘
                             │
                    ┌────────┴────────┐
                    │   CORE DOMAIN   │
                    │  Models, Types  │
                    │  Shared Logic   │
                    └─────────────────┘
```

---

## Decision Log

Record every significant architectural decision. Format:

```
### [DECISION-XXX] Title
**Date:** YYYY-MM-DD
**Status:** Proposed | Accepted | Deprecated | Superseded by DECISION-XXX
**Context:** What situation prompted this decision?
**Decision:** What did we decide?
**Rationale:** Why this approach over alternatives?
**Consequences:** What are the implications?
```

---

### [DECISION-001] Primary Database Selection

**Date:** [DATE]
**Status:** Proposed

**Context:** 
Need to store market data (OHLCV), trade history, positions, and system state.

**Options Considered:**
1. PostgreSQL — Battle-tested, excellent ecosystem, JSONB for flexibility
2. TimescaleDB — PostgreSQL extension optimized for time-series
3. QuestDB — Purpose-built for time-series, very fast ingestion
4. SQLite — Simple, no server, good for development

**Decision:** 
[TO BE DECIDED]

**Rationale:**
[TO BE FILLED]

**Consequences:**
[TO BE FILLED]

---

### [DECISION-002] Async vs Sync Architecture

**Date:** [DATE]
**Status:** Proposed

**Context:**
Trading systems need to handle multiple concurrent data streams (market data, order updates, signals).

**Options Considered:**
1. Sync + Threading — Simple mental model, GIL limitations
2. AsyncIO — Single-threaded concurrency, good for I/O bound
3. Multiprocessing — True parallelism, complex IPC
4. Hybrid — Async for I/O, multiprocessing for CPU-bound

**Decision:**
[TO BE DECIDED]

**Rationale:**
[TO BE FILLED]

**Consequences:**
[TO BE FILLED]

---

### [DECISION-003] Backtest Engine Design

**Date:** [DATE]
**Status:** Proposed

**Context:**
Need to simulate trading strategies on historical data accurately.

**Key Requirements:**
- No look-ahead bias
- Realistic fill simulation
- Reproducible results
- Fast iteration for research

**Options Considered:**
1. Event-driven — Process events chronologically, realistic but slower
2. Vectorized — Pandas/numpy operations, fast but less realistic
3. Hybrid — Vectorized signals, event-driven execution

**Decision:**
[TO BE DECIDED]

**Rationale:**
[TO BE FILLED]

**Consequences:**
[TO BE FILLED]

---

## Data Flow

### Market Data Pipeline

```
[External Source] → [Ingestion] → [Normalization] → [Storage] → [Distribution]
                                                          ↓
                                                    [Signals]
                                                          ↓
                                                    [Risk Check]
                                                          ↓
                                                    [Execution]
```

### Order Lifecycle

```
[Signal] → [Order Created] → [Risk Approved] → [Sent to Broker]
                                                      ↓
[Filled] ← [Partially Filled] ← [Acknowledged] ← [Accepted]
    ↓
[Position Updated] → [P&L Calculated]
```

---

## Component Boundaries

### Data Layer
- **Owns:** Market data, OHLCV storage, data quality
- **Exposes:** Clean, normalized price data
- **Does NOT:** Make trading decisions, know about positions

### Signals Layer
- **Owns:** Alpha generation, indicator calculation
- **Exposes:** Trading signals with confidence/strength
- **Does NOT:** Execute trades, manage risk

### Risk Layer
- **Owns:** Position limits, exposure management, drawdown controls
- **Exposes:** Approved order sizes, risk metrics
- **Does NOT:** Generate signals, route orders

### Execution Layer
- **Owns:** Order routing, fill management, broker communication
- **Exposes:** Order status, execution reports
- **Does NOT:** Decide what to trade, calculate position sizes

---

## External Dependencies

| Dependency | Purpose | Criticality | Fallback |
|------------|---------|-------------|----------|
| [Broker API] | Order execution | Critical | [TBD] |
| [Data Provider] | Market data | Critical | [TBD] |
| [Database] | State storage | Critical | [TBD] |

---

## Performance Requirements

| Metric | Target | Rationale |
|--------|--------|-----------|
| Signal latency | < X ms | [TBD] |
| Order submission | < X ms | [TBD] |
| Backtest speed | X years/minute | [TBD] |
| Data ingestion | X events/second | [TBD] |

---

## Security Considerations

- API keys stored in environment variables or secrets manager, never in code
- All external communication over TLS
- Broker API credentials have minimum required permissions
- Audit log for all trading decisions
- Rate limiting on API endpoints

---

## Future Considerations

Things we've explicitly deferred but should revisit:

- [ ] Multi-asset class support
- [ ] Distributed deployment
- [ ] Real-time risk dashboard
- [ ] Strategy marketplace
- [ ] ML-based signals

---

## Glossary

| Term | Definition |
|------|------------|
| Alpha | Excess return above benchmark |
| Drawdown | Peak-to-trough decline in portfolio value |
| Fill | Executed portion of an order |
| Slippage | Difference between expected and actual execution price |
| OHLCV | Open, High, Low, Close, Volume — standard price bar format |

---

*Last updated: [DATE]*
