# Polytrader System Architecture Diagrams

**Version**: 1.0  
**Last Updated**: 2026-01-20

---

## Table of Contents

1. [High-Level System Architecture](#high-level-system-architecture)
2. [Component Architecture](#component-architecture)
3. [Data Flow Architecture](#data-flow-architecture)
4. [Agent Framework Architecture](#agent-framework-architecture)
5. [Database Schema](#database-schema)
6. [API Integration Architecture](#api-integration-architecture)
7. [Deployment Architecture](#deployment-architecture)

---

## High-Level System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         POLYTRADER SYSTEM                            │
│                     Autonomous Trading Platform                      │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                          EXTERNAL APIS                               │
├─────────────────────────────────────────────────────────────────────┤
│  Polymarket Gamma API  │  CLOB API  │  Data API  │  WebSocket API  │
│  (Market Data)         │  (Trading) │  (Account) │  (Real-time)    │
└──────────────┬──────────────────────┬──────────────────┬────────────┘
               │                      │                  │
               │ Rate Limiting        │ Circuit Breakers │
               │ Caching              │ Retry Logic      │
               ▼                      ▼                  ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        API CLIENT LAYER                              │
├─────────────────────────────────────────────────────────────────────┤
│  GammaClient  │  CLOBClient  │  DataClient  │  WebSocketClient     │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      ORCHESTRATION LAYER                             │
├─────────────────────────────────────────────────────────────────────┤
│                    TradingOrchestrator                               │
│  ┌──────────────────────────────────────────────────────────┐      │
│  │  EventBus  │  TaskScheduler  │  AutonomousSystem         │      │
│  └──────────────────────────────────────────────────────────┘      │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                       AGENT FRAMEWORK                                │
├─────────────────────────────────────────────────────────────────────┤
│  Agent 1  │  Agent 2  │  Agent 3  │  Agent 4  │  Agent 5  │ Agent 6│
│  (Value)  │(Sentiment)│(Arbitrage)│(Info Edge)│ (Timing) │(Mkt Mkr)│
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      TRADING PIPELINE                                │
├─────────────────────────────────────────────────────────────────────┤
│  SignalEngine → TradePlanner → RiskManager → ExecutionEngine       │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                       DATA LAYER                                     │
├─────────────────────────────────────────────────────────────────────┤
│  Repositories  │  Database  │  Cache  │  Storage                    │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    POSTGRESQL DATABASE                               │
├─────────────────────────────────────────────────────────────────────┤
│  Markets  │  OHLCV  │  Orders  │  Positions  │  Strategies  │ ...  │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                      OBSERVABILITY                                   │
├─────────────────────────────────────────────────────────────────────┤
│  Prometheus Metrics  │  Structured Logs  │  OpenTelemetry Traces   │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Component Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    COMPONENT BREAKDOWN                               │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                      API LAYER (FastAPI)                             │
├─────────────────────────────────────────────────────────────────────┤
│  /api/markets     - Market data endpoints                           │
│  /api/orders      - Order management                                │
│  /api/positions   - Position tracking                               │
│  /api/strategies  - Strategy management                             │
│  /api/agents      - Agent competition                               │
│  /api/metrics     - Prometheus metrics                              │
│  /health/*        - Health checks                                   │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    ORCHESTRATION LAYER                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           TradingOrchestrator                         │          │
│  │  - Coordinates all trading activities                │          │
│  │  - Manages lifecycle (startup/shutdown)              │          │
│  │  - Schedules periodic tasks                          │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           AutonomousSystem                            │          │
│  │  - Agent competition management                      │          │
│  │  - Performance monitoring                            │          │
│  │  - Dynamic strategy allocation                       │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           EventBus                                    │          │
│  │  - Event-driven communication                        │          │
│  │  - Decouples components                              │          │
│  │  - Async event handling                              │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    SIGNAL GENERATION                                 │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           SignalEngine                                │          │
│  │  - Parallel strategy execution (ThreadPoolExecutor)  │          │
│  │  - Signal aggregation                                │          │
│  │  - Strategy registry management                      │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           TradePlanner                                │          │
│  │  - Market filtering                                  │          │
│  │  - Position sizing                                   │          │
│  │  - Order creation                                    │          │
│  │  - HRP reweighting                                   │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    RISK MANAGEMENT                                   │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           PolymarketRiskManager                       │          │
│  │  - Position limits                                   │          │
│  │  - Exposure checks                                   │          │
│  │  - Kelly criterion sizing                            │          │
│  │  - Tail risk monitoring                              │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    EXECUTION                                         │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────────────────────────────────────────┐          │
│  │           ExecutionEngine                             │          │
│  │  - Order placement                                   │          │
│  │  - Order tracking                                    │          │
│  │  - Fill monitoring                                   │          │
│  │  - Slippage tracking                                 │          │
│  └──────────────────────────────────────────────────────┘          │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Data Flow Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    TRADING LOOP DATA FLOW                            │
└─────────────────────────────────────────────────────────────────────┘

1. MARKET DATA INGESTION
   ┌─────────────┐
   │ Polymarket  │
   │   APIs      │
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐     ┌─────────────┐
   │ API Clients │────▶│   Cache     │
   └──────┬──────┘     └─────────────┘
          │
          ▼
   ┌─────────────┐
   │ Repositories│
   └──────┬──────┘
          │
          ▼
   ┌─────────────┐
   │  Database   │
   └─────────────┘

2. SIGNAL GENERATION
   ┌─────────────┐
   │  Database   │
   └──────┬──────┘
          │ Load Markets
          ▼
   ┌─────────────────────────────────────┐
   │      SignalEngine                    │
   │  ┌─────────────────────────────┐   │
   │  │ Parallel Strategy Execution │   │
   │  │  - Agent 1 Strategy 1       │   │
   │  │  - Agent 1 Strategy 2       │   │
   │  │  - Agent 2 Strategy 1       │   │
   │  │  - ...                      │   │
   │  │  - Agent 6 Strategy 1       │   │
   │  └─────────────────────────────┘   │
   └──────┬──────────────────────────────┘
          │ Raw Signals
          ▼
   ┌─────────────────────────────────────┐
   │      SignalAggregator                │
   │  - Combine signals                   │
   │  - Resolve conflicts                 │
   │  - Apply weights                     │
   └──────┬──────────────────────────────┘
          │ Aggregated Signals
          ▼

3. TRADE PLANNING
   ┌─────────────────────────────────────┐
   │      TradePlanner                    │
   │  - Filter by signal strength        │
   │  - Calculate position sizes         │
   │  - Apply HRP reweighting            │
   │  - Create orders                    │
   └──────┬──────────────────────────────┘
          │ Planned Orders
          ▼

4. RISK MANAGEMENT
   ┌─────────────────────────────────────┐
   │      RiskManager                     │
   │  - Check position limits            │
   │  - Validate exposure                │
   │  - Apply Kelly sizing               │
   │  - Reject risky orders              │
   └──────┬──────────────────────────────┘
          │ Approved Orders
          ▼

5. EXECUTION
   ┌─────────────────────────────────────┐
   │      ExecutionEngine                 │
   │  - Place orders via CLOB API        │
   │  - Track order status               │
   │  - Monitor fills                    │
   └──────┬──────────────────────────────┘
          │ Execution Results
          ▼
   ┌─────────────┐
   │  Database   │
   │  - Orders   │
   │  - Trades   │
   │  - Positions│
   └─────────────┘

6. MONITORING
   ┌─────────────┐
   │  Database   │
   └──────┬──────┘
          │
          ▼
   ┌─────────────────────────────────────┐
   │      PerformanceMonitor              │
   │  - Calculate PnL                    │
   │  - Track metrics                    │
   │  - Update agent scores              │
   └──────┬──────────────────────────────┘
          │ Metrics
          ▼
   ┌─────────────┐
   │ Prometheus  │
   └─────────────┘
```

---

## Agent Framework Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    AGENT COMPETITION FRAMEWORK                       │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│                    AgentCompetition                                  │
│  - Manages 6 agents                                                 │
│  - Tracks performance                                               │
│  - Allocates capital dynamically                                    │
└──────────────┬──────────────────────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                         AGENTS                                        │
├──────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐        │
│  │   Agent 1      │  │   Agent 2      │  │   Agent 3      │        │
│  │  Value Hunter  │  │  Sentiment     │  │  Arbitrage     │        │
│  ├────────────────┤  ├────────────────┤  ├────────────────┤        │
│  │ Strategies:    │  │ Strategies:    │  │ Strategies:    │        │
│  │ - Value Select │  │ - Mean Revert  │  │ - Stat Arb     │        │
│  │ - Clear Win    │  │ - Contrarian   │  │ - Corr Arb     │        │
│  └────────────────┘  └────────────────┘  └────────────────┘        │
│                                                                       │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐        │
│  │   Agent 4      │  │   Agent 5      │  │   Agent 6      │        │
│  │  Info Edge     │  │  Timing Master │  │  Market Maker  │        │
│  ├────────────────┤  ├────────────────┤  ├────────────────┤        │
│  │ Strategies:    │  │ Strategies:    │  │ Strategies:    │        │
│  │ - Whale Follow │  │ - Enhanced     │  │ - Orderflow    │        │
│  └────────────────┘  └────────────────┘  └────────────────┘        │
│                                                                       │
└───────────────────────────────┬───────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    StrategyRegistry                                   │
│  - Registers all strategies                                          │
│  - Provides strategy lookup                                          │
│  - Manages strategy lifecycle                                        │
└───────────────────────────────┬───────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    BaseStrategy (Abstract)                            │
│  - analyze_market()                                                  │
│  - generate_signal()                                                 │
│  - calculate_signal_strength()                                       │
└───────────────────────────────┬───────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    Strategy Implementation                            │
│  - Market analysis logic                                             │
│  - Signal generation                                                 │
│  - Confidence scoring                                                │
└──────────────────────────────────────────────────────────────────────┘

PERFORMANCE TRACKING:
┌──────────────────────────────────────────────────────────────────────┐
│                    ICCalculator                                       │
│  - Information Coefficient calculation                               │
│  - Rank correlation analysis                                         │
│  - Strategy validation                                               │
└───────────────────────────────────────────────────────────────────────┘

CAPITAL ALLOCATION:
┌──────────────────────────────────────────────────────────────────────┐
│  Agent Performance → IC Metrics → Capital Allocation                 │
│                                                                       │
│  High IC → More capital                                              │
│  Low IC  → Less capital                                              │
│  Negative IC → Disable agent                                         │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Database Schema

```
┌─────────────────────────────────────────────────────────────────────┐
│                    DATABASE SCHEMA OVERVIEW                          │
└─────────────────────────────────────────────────────────────────────┘

MARKET DATA:
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   markets    │────▶│   outcomes   │     │  ohlcv_bars  │
├──────────────┤     ├──────────────┤     ├──────────────┤
│ id (PK)      │     │ id (PK)      │     │ id (PK)      │
│ slug         │     │ market_id    │     │ market_id    │
│ question     │     │ title        │     │ timestamp    │
│ category     │     │ price        │     │ open         │
│ status       │     │ ...          │     │ high         │
│ volume_total │     └──────────────┘     │ low          │
│ ...          │                          │ close        │
└──────────────┘                          │ volume       │
                                          └──────────────┘

TRADING:
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   orders     │────▶│    trades    │────▶│  positions   │
├──────────────┤     ├──────────────┤     ├──────────────┤
│ id (PK)      │     │ id (PK)      │     │ id (PK)      │
│ market_id    │     │ order_id     │     │ market_id    │
│ outcome_id   │     │ market_id    │     │ outcome_id   │
│ side         │     │ price        │     │ quantity     │
│ type         │     │ quantity     │     │ avg_price    │
│ price        │     │ timestamp    │     │ pnl          │
│ quantity     │     │ ...          │     │ ...          │
│ status       │     └──────────────┘     └──────────────┘
│ ...          │
└──────────────┘

SIGNALS & STRATEGIES:
┌──────────────┐     ┌──────────────────┐     ┌──────────────────┐
│   signals    │     │strategy_results  │     │strategy_perf     │
├──────────────┤     ├──────────────────┤     ├──────────────────┤
│ id (PK)      │     │ id (PK)          │     │ id (PK)          │
│ market_id    │     │ strategy_name    │     │ strategy_name    │
│ strategy_name│     │ market_id        │     │ timestamp        │
│ direction    │     │ signal_direction │     │ total_trades     │
│ strength     │     │ signal_strength  │     │ win_rate         │
│ confidence   │     │ realized_return  │     │ sharpe_ratio     │
│ ...          │     │ ...              │     │ ...              │
└──────────────┘     └──────────────────┘     └──────────────────┘

TRADER INTELLIGENCE:
┌──────────────────┐     ┌──────────────────────┐
│ trader_profiles  │────▶│trader_market_activity│
├──────────────────┤     ├──────────────────────┤
│ address (PK)     │     │ id (PK)              │
│ total_volume     │     │ trader_address       │
│ total_pnl        │     │ market_id            │
│ win_rate         │     │ volume               │
│ sharpe_ratio     │     │ pnl                  │
│ ...              │     │ ...                  │
└──────────────────┘     └──────────────────────┘

FACTOR ANALYSIS:
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│market_factor_    │     │daily_factor_     │     │strategy_ic_      │
│scores            │     │returns           │     │metrics           │
├──────────────────┤     ├──────────────────┤     ├──────────────────┤
│ id (PK)          │     │ id (PK)          │     │ id (PK)          │
│ market_id        │     │ factor_name      │     │ strategy_name    │
│ timestamp        │     │ date             │     │ ic_value         │
│ liquidity_score  │     │ factor_return    │     │ p_value          │
│ volume_score     │     │ ...              │     │ sample_size      │
│ momentum_score   │     └──────────────────┘     │ ...              │
│ ...              │                              └──────────────────┘
└──────────────────┘

MONITORING:
┌──────────────────┐     ┌──────────────────┐
│ orderbook_       │     │ risk_controls    │
│ snapshots        │     ├──────────────────┤
├──────────────────┤     │ id (PK)          │
│ id (PK)          │     │ rule_type        │
│ market_id        │     │ threshold        │
│ timestamp        │     │ current_value    │
│ best_bid         │     │ status           │
│ best_ask         │     │ ...              │
│ spread           │     └──────────────────┘
│ ...              │
└──────────────────┘
```

---

## API Integration Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    API INTEGRATION LAYERS                            │
└─────────────────────────────────────────────────────────────────────┘

EXTERNAL APIs:
┌──────────────────────────────────────────────────────────────────────┐
│                         Polymarket APIs                               │
├──────────────────────────────────────────────────────────────────────┤
│  Gamma API         │  CLOB API         │  Data API                   │
│  (Market Data)     │  (Trading)        │  (Account Data)             │
│  - Markets         │  - Place Order    │  - Positions                │
│  - Prices          │  - Cancel Order   │  - Trade History            │
│  - Orderbook       │  - Order Status   │  - Balance                  │
│  - OHLCV           │  - Orderbook      │  - Transactions             │
└──────────────────────────────────────────────────────────────────────┘
               │                      │                  │
               │ HTTPS                │ HTTPS            │ HTTPS
               ▼                      ▼                  ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    RESILIENCE LAYER                                   │
├──────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Rate Limiters                               │        │
│  │  - Token Bucket Algorithm                               │        │
│  │  - Per-API rate limits                                  │        │
│  │  - Burst capacity                                       │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Circuit Breakers                            │        │
│  │  - Failure threshold: 10                                │        │
│  │  - Timeout: 60 seconds                                  │        │
│  │  - States: Closed → Open → Half-Open                   │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Retry Logic                                 │        │
│  │  - Exponential backoff                                  │        │
│  │  - Max attempts: 3                                      │        │
│  │  - Retry budget enforcement                             │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Caching Layer                               │        │
│  │  - In-memory TTL cache                                  │        │
│  │  - Redis migration ready                                │        │
│  │  - Cache warming on startup                             │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
└───────────────────────────────┬───────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    API CLIENTS                                        │
├──────────────────────────────────────────────────────────────────────┤
│  GammaClient       │  CLOBClient       │  DataClient                 │
│  - get_markets()   │  - place_order()  │  - get_positions()          │
│  - get_market()    │  - cancel_order() │  - get_trades()             │
│  - get_orderbook() │  - get_orders()   │  - get_balance()            │
│  - get_ohlcv()     │  - get_orderbook()│  - get_transactions()       │
└──────────────────────────────────────────────────────────────────────┘

MONITORING:
┌──────────────────────────────────────────────────────────────────────┐
│                    API Metrics                                        │
├──────────────────────────────────────────────────────────────────────┤
│  - Request count by endpoint                                         │
│  - Request latency (p50, p95, p99)                                   │
│  - Error rate by type                                                │
│  - Circuit breaker state                                             │
│  - Rate limiter utilization                                          │
│  - Cache hit rate                                                    │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Deployment Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    DEPLOYMENT ARCHITECTURE                           │
└─────────────────────────────────────────────────────────────────────┘

PHASE 1: Single Instance (Current)
┌──────────────────────────────────────────────────────────────────────┐
│                         Server / VM                                   │
├──────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              FastAPI Application                         │        │
│  │  - Port 8000                                            │        │
│  │  - Uvicorn workers: 4                                   │        │
│  │  - Handles API requests                                 │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Trading Loop                                │        │
│  │  - Separate process                                     │        │
│  │  - Runs continuously                                    │        │
│  │  - Manages trading operations                           │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              PostgreSQL                                  │        │
│  │  - Port 5432                                            │        │
│  │  - Connection pool: 20 base + 40 overflow              │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
└──────────────────────────────────────────────────────────────────────┘

PHASE 2: Horizontal Scaling (6-12 months)
┌──────────────────────────────────────────────────────────────────────┐
│                         Load Balancer                                 │
│                         (Nginx / HAProxy)                            │
└───────────────────────────┬───────────────────────────────────────────┘
                            │
            ┌───────────────┼───────────────┐
            │               │               │
            ▼               ▼               ▼
┌───────────────┐  ┌───────────────┐  ┌───────────────┐
│  App Server 1 │  │  App Server 2 │  │  App Server 3 │
├───────────────┤  ├───────────────┤  ├───────────────┤
│ FastAPI       │  │ FastAPI       │  │ FastAPI       │
│ Trading Loop  │  │ Trading Loop  │  │ Trading Loop  │
└───────┬───────┘  └───────┬───────┘  └───────┬───────┘
        │                  │                  │
        └──────────────────┼──────────────────┘
                           │
                           ▼
            ┌──────────────────────────────┐
            │         Redis Cache          │
            │  - Shared cache              │
            │  - Session storage           │
            └──────────────┬───────────────┘
                           │
                           ▼
            ┌──────────────────────────────┐
            │    PostgreSQL Primary        │
            │  - Write operations          │
            └──────────────┬───────────────┘
                           │
            ┌──────────────┼──────────────┐
            │              │              │
            ▼              ▼              ▼
┌───────────────┐  ┌───────────────┐  ┌───────────────┐
│  Read Replica │  │  Read Replica │  │  Read Replica │
│  - Read ops   │  │  - Read ops   │  │  - Read ops   │
└───────────────┘  └───────────────┘  └───────────────┘

MONITORING STACK:
┌──────────────────────────────────────────────────────────────────────┐
│                                                                       │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐           │
│  │ Prometheus  │────▶│   Grafana   │     │   Loki      │           │
│  │  (Metrics)  │     │ (Dashboard) │     │   (Logs)    │           │
│  └─────────────┘     └─────────────┘     └─────────────┘           │
│                                                                       │
└──────────────────────────────────────────────────────────────────────┘

KUBERNETES DEPLOYMENT (Future):
┌──────────────────────────────────────────────────────────────────────┐
│                         Kubernetes Cluster                            │
├──────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Ingress Controller                          │        │
│  │  - Load balancing                                       │        │
│  │  - SSL termination                                      │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              API Deployment                              │        │
│  │  - Replicas: 3                                          │        │
│  │  - Auto-scaling                                         │        │
│  │  - Rolling updates                                      │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              Trading Deployment                          │        │
│  │  - Replicas: 1 (stateful)                              │        │
│  │  - Leader election                                      │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────┐        │
│  │              PostgreSQL StatefulSet                      │        │
│  │  - Persistent volumes                                   │        │
│  │  - Automated backups                                    │        │
│  └─────────────────────────────────────────────────────────┘        │
│                                                                       │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Performance Characteristics

### Latency Targets

| Component              | Target (p95) | Current Estimate |
|------------------------|--------------|------------------|
| Signal Generation      | < 100ms      | ~50ms            |
| Trade Planning         | < 500ms      | ~200ms           |
| Risk Check             | < 50ms       | ~20ms            |
| Order Placement        | < 1000ms     | ~500ms           |
| Database Query         | < 10ms       | ~5ms             |
| API Call (cached)      | < 50ms       | ~20ms            |
| API Call (uncached)    | < 500ms      | ~300ms           |

### Throughput Targets

| Operation              | Target       | Current Estimate |
|------------------------|--------------|------------------|
| Markets Processed      | 100+/cycle   | 100              |
| Signals Generated      | 1000+/min    | ~600/min         |
| Orders Placed          | 100+/min     | ~50/min          |
| Database Queries       | 1000+/sec    | ~500/sec         |

### Resource Usage

| Resource               | Current      | Max (Phase 1)    |
|------------------------|--------------|------------------|
| Memory                 | ~2GB         | 4GB              |
| CPU                    | ~20%         | 80%              |
| Database Connections   | ~10          | 60               |
| Disk I/O               | Low          | Medium           |

---

## Security Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    SECURITY LAYERS                                   │
└─────────────────────────────────────────────────────────────────────┘

1. NETWORK SECURITY
   ┌─────────────────────────────────────────────────────────┐
   │  - HTTPS/TLS for all external communication            │
   │  - Firewall rules (only necessary ports open)          │
   │  - VPC/Private network for database                    │
   └─────────────────────────────────────────────────────────┘

2. AUTHENTICATION & AUTHORIZATION
   ┌─────────────────────────────────────────────────────────┐
   │  - API key authentication for Polymarket APIs          │
   │  - HMAC signatures for CLOB API                        │
   │  - Private key for wallet operations                   │
   │  - Environment variable isolation                      │
   └─────────────────────────────────────────────────────────┘

3. DATA SECURITY
   ┌─────────────────────────────────────────────────────────┐
   │  - Encrypted database connections (SSL)                │
   │  - Secrets stored in environment variables             │
   │  - No credentials in code or logs                      │
   │  - Regular database backups                            │
   └─────────────────────────────────────────────────────────┘

4. APPLICATION SECURITY
   ┌─────────────────────────────────────────────────────────┐
   │  - Input validation                                    │
   │  - SQL injection prevention (ORM)                      │
   │  - Rate limiting                                       │
   │  - Circuit breakers                                    │
   └─────────────────────────────────────────────────────────┘
```

---

## Conclusion

This document provides comprehensive architectural diagrams for the Polytrader system. For implementation details, refer to:

- **Deployment**: `docs/DEPLOYMENT_RUNBOOK.md`
- **Configuration**: `docs/ENVIRONMENT_VARIABLES.md`
- **Infrastructure**: `docs/INFRASTRUCTURE_AUDIT_SUMMARY.md`
- **Engineering Review**: `docs/CTO_ENGINEERING_REVIEW_COMPLETE.md`

**Document Version**: 1.0  
**Last Updated**: 2026-01-20  
**Next Review**: 2026-04-20
