# Orchestration Layer Agent - Prompt

## Mission

Design and implement the orchestration layer that runs the Polytrader system autonomously. This includes the main trading loop, scheduled tasks, event-driven workflows, and system lifecycle management. You are building the "brain" that coordinates all other components.

## Context

You are working on **Polytrader**, a quantitative trading platform for Polymarket prediction markets. The system has all core components (data ingestion, signals, risk, execution) but **lacks orchestration** - there's no main loop to run everything together. This is the **#1 critical blocker** for production deployment.

### Current State

**What Exists:**
- ✅ All core components functional (data, signals, risk, execution)
- ✅ `TradePlanner` class that orchestrates trade planning workflow
- ✅ Individual services can be called manually
- ✅ Database and storage layer ready
- ✅ Configuration management (`Settings` class)
- ✅ Logging infrastructure

**What's Missing:**
- ❌ No main trading loop/orchestrator
- ❌ No scheduled task execution
- ❌ No event-driven architecture
- ❌ No workflow management
- ❌ No system lifecycle management (startup, shutdown, health checks)
- ❌ No decision on async vs sync architecture (see ARCHITECTURE.md DECISION-002)

### Key Files

- **Trade Planning**: `src/polytrader/signals/polymarket/trade_planner.py`
  - `TradePlanner` class - Orchestrates market filtering → signal generation → risk → execution
  - Methods: `plan_trades()`, `execute_planned_trades()`

- **Data Ingestion**: `src/polytrader/data/ingestion/`
  - `MarketDiscoveryService` - Discovers markets
  - `PriceIngestionService` - Ingests price data
  - `OrderbookIngestionService` - Ingests orderbook
  - `RealtimeIngestionService` - Real-time WebSocket
  - `BackfillService` - Historical backfill

- **Execution**: `src/polytrader/execution/polymarket/execution_service.py`
  - `PolymarketExecutionService` - Executes orders

- **Configuration**: `src/polytrader/core/config.py`
  - `Settings` class - Centralized configuration

- **Logging**: `src/polytrader/core/logging.py`
  - Structured logging setup

- **Architecture Decision**: `ARCHITECTURE.md` (DECISION-002 - Async vs Sync)

## Objectives

### 1. Architecture Decision: Async vs Sync

**Critical Decision Required** (see `ARCHITECTURE.md` DECISION-002):

Evaluate and decide on concurrency model:

**Options:**
- **Option A: Sync + Threading** - Simple, GIL limitations
- **Option B: AsyncIO** - Single-threaded concurrency, good for I/O
- **Option C: Multiprocessing** - True parallelism, complex IPC
- **Option D: Hybrid** - Async for I/O, multiprocessing for CPU-bound

**Deliverable:**
- [ ] Document decision in `ARCHITECTURE.md`
- [ ] Update `pyproject.toml` dependencies if needed
- [ ] Create architecture diagram showing concurrency model

**Recommendation**: Start with **AsyncIO** (Option B) for I/O-bound operations (API calls, database), as most operations are I/O-bound. Can add multiprocessing later for CPU-intensive signal generation.

### 2. Main Trading Loop

Create the core orchestrator that runs the trading system:

**Deliverables:**
- [ ] **Main Orchestrator Class**: `src/polytrader/orchestration/trading_loop.py`
  - Main loop that coordinates all components
  - Handles startup/shutdown gracefully
  - Error recovery and circuit breakers
  - Health monitoring

- [ ] **Workflow Definition**: Define the trading cycle
  ```
  1. Market Discovery (periodic, e.g., every 5 minutes)
  2. Data Ingestion (continuous or periodic)
  3. Signal Generation (periodic, e.g., every 1 minute)
  4. Risk Validation (per signal)
  5. Order Execution (per validated signal)
  6. Position Monitoring (continuous)
  7. Resolution Monitoring (periodic, e.g., every 10 minutes)
  ```

- [ ] **State Management**: Track system state
  - Active markets being monitored
  - Open positions
  - Pending orders
  - System health status

### 3. Scheduled Task System

Implement task scheduling for periodic operations:

**Deliverables:**
- [ ] **Task Scheduler**: `src/polytrader/orchestration/scheduler.py`
  - Schedule periodic tasks (market discovery, signal generation, etc.)
  - Support cron-like scheduling
  - Handle task failures gracefully
  - Task prioritization

- [ ] **Scheduled Tasks**:
  - [ ] Market Discovery (every 5-15 minutes)
  - [ ] Signal Generation (every 1-5 minutes)
  - [ ] Resolution Monitoring (every 10 minutes)
  - [ ] Data Quality Checks (every hour)
  - [ ] Performance Reporting (daily)

**Options for Implementation:**
- **APScheduler** (recommended) - Python library, async support
- **Celery** - Distributed task queue (overkill for single instance)
- **Custom scheduler** - Simple but more maintenance

### 4. Event-Driven Architecture (Optional but Recommended)

Design event system for component communication:

**Deliverables:**
- [ ] **Event Bus**: `src/polytrader/orchestration/events.py`
  - Event definitions (MarketDiscovered, SignalGenerated, OrderFilled, etc.)
  - Event publisher/subscriber pattern
  - Event handlers for each component

- [ ] **Event Handlers**:
  - Market discovered → Trigger data ingestion
  - Signal generated → Trigger risk validation
  - Order filled → Trigger position update
  - Market resolved → Trigger settlement

**Options:**
- **Simple in-memory event bus** (recommended for start)
- **Redis pub/sub** (for distributed systems)
- **Message queue** (RabbitMQ, Kafka - overkill initially)

### 5. System Lifecycle Management

Handle system startup, shutdown, and health:

**Deliverables:**
- [ ] **Lifecycle Manager**: `src/polytrader/orchestration/lifecycle.py`
  - Startup sequence (initialize components, load state)
  - Graceful shutdown (finish current tasks, close connections)
  - Health checks (component status, database connectivity)
  - Recovery from failures

- [ ] **Main Entry Point**: `src/polytrader/main.py` or `scripts/run_trader.py`
  - CLI interface
  - Configuration loading
  - Orchestrator initialization
  - Signal handling (SIGTERM, SIGINT)

### 6. Configuration & Monitoring

Make orchestration configurable and observable:

**Deliverables:**
- [ ] **Orchestration Config**: Add to `Settings` class
  - Trading loop interval
  - Task schedules
  - Circuit breaker thresholds
  - Health check intervals

- [ ] **Metrics**: Export orchestration metrics
  - Loop execution time
  - Task execution counts/failures
  - System uptime
  - Component health status

## Technical Requirements

### Component Integration

You need to integrate with:

1. **Data Ingestion Services**:
   ```python
   from polytrader.data.ingestion import MarketDiscoveryService, PriceIngestionService
   discovery = MarketDiscoveryService(database=db)
   discovery.discover_markets(status="open", limit=100)
   ```

2. **Trade Planner**:
   ```python
   from polytrader.signals.polymarket import TradePlanner
   planner = TradePlanner(database=db)
   orders = planner.plan_trades(account_equity=Decimal("10000"), max_trades=10)
   planner.execute_planned_trades(orders, markets)
   ```

3. **Execution Service**:
   ```python
   from polytrader.execution.polymarket import PolymarketExecutionService
   execution = PolymarketExecutionService(database=db)
   execution.execute_order(order, market)
   ```

4. **Resolution Monitor**:
   ```python
   from polytrader.execution.polymarket import ResolutionMonitor
   monitor = ResolutionMonitor(database=db)
   monitor.monitor_resolutions(market_ids)
   ```

### Error Handling

- Use circuit breakers for failing components
- Retry logic with exponential backoff
- Graceful degradation (continue with other components if one fails)
- Alert on critical failures

### Performance Requirements

- Main loop should complete in <10 seconds
- Support 100+ concurrent markets
- Handle 1000+ signals per minute
- Database queries should be optimized (use existing repositories)

## Architecture Design

### Recommended Structure

```
src/polytrader/orchestration/
├── __init__.py
├── trading_loop.py          # Main orchestrator
├── scheduler.py              # Task scheduling
├── events.py                 # Event system (optional)
├── lifecycle.py             # Startup/shutdown
└── config.py                 # Orchestration-specific config
```

### Main Loop Pseudocode

```python
class TradingOrchestrator:
    async def run(self):
        # Startup
        await self.startup()
        
        # Main loop
        while self.running:
            try:
                # 1. Market Discovery (periodic)
                if self.should_discover_markets():
                    await self.discover_markets()
                
                # 2. Data Ingestion (continuous/periodic)
                await self.ingest_data()
                
                # 3. Signal Generation (periodic)
                if self.should_generate_signals():
                    await self.generate_signals()
                
                # 4. Trade Planning & Execution
                await self.plan_and_execute_trades()
                
                # 5. Resolution Monitoring (periodic)
                if self.should_check_resolutions():
                    await self.monitor_resolutions()
                
                # 6. Health Checks
                await self.check_health()
                
                # Wait before next iteration
                await asyncio.sleep(self.loop_interval)
                
            except Exception as e:
                logger.error("orchestration_error", error=str(e))
                await self.handle_error(e)
    
    async def startup(self):
        # Initialize components
        # Load state from database
        # Start background tasks
        pass
    
    async def shutdown(self):
        # Stop accepting new tasks
        # Finish current tasks
        # Close connections
        pass
```

## Acceptance Criteria

### Phase 1: Basic Orchestration (Week 1)
- [ ] Main trading loop runs continuously
- [ ] Can discover markets on schedule
- [ ] Can generate signals on schedule
- [ ] Can execute trades from signals
- [ ] Graceful shutdown works
- [ ] Basic error handling

### Phase 2: Production Ready (Week 2)
- [ ] All scheduled tasks working
- [ ] Event system implemented (if chosen)
- [ ] Health monitoring in place
- [ ] Circuit breakers for failing components
- [ ] Configuration externalized
- [ ] Metrics exported

### Phase 3: Robustness (Week 2)
- [ ] Handles component failures gracefully
- [ ] Can recover from errors
- [ ] Performance optimized
- [ ] Documentation complete

## Testing Strategy

1. **Unit Tests**: Test individual orchestration components
2. **Integration Tests**: Test full trading loop with mock data
3. **End-to-End Tests**: Test with real database (populated by Data Engineering agent)
4. **Failure Tests**: Test error recovery, circuit breakers

## Dependencies

- All existing Polytrader components (data, signals, risk, execution)
- Database (PostgreSQL)
- Configuration system
- Logging system

## Success Metrics

- **Uptime**: System runs 24/7 without manual intervention
- **Latency**: Main loop completes in <10 seconds
- **Reliability**: Handles component failures gracefully
- **Observability**: All operations logged and metered

## Getting Started

1. **Review Architecture Decision**:
   ```bash
   cat ARCHITECTURE.md  # Read DECISION-002
   ```

2. **Review Existing Components**:
   ```bash
   cat src/polytrader/signals/polymarket/trade_planner.py
   cat src/polytrader/data/ingestion/market_discovery.py
   cat src/polytrader/execution/polymarket/execution_service.py
   ```

3. **Review Configuration**:
   ```bash
   cat src/polytrader/core/config.py
   ```

4. **Make Architecture Decision**:
   - Evaluate async vs sync
   - Document decision
   - Choose task scheduling library

5. **Start Building**:
   - Begin with simple main loop
   - Add scheduled tasks incrementally
   - Add error handling and monitoring

## Questions to Answer

- What's the optimal loop interval? (balance between responsiveness and resource usage)
- How to handle long-running tasks? (async, background threads, separate processes)
- What's the best scheduling library? (APScheduler, Celery, custom)
- How to coordinate between components? (events, direct calls, message queue)
- How to handle state persistence? (database, in-memory, hybrid)

## Notes

- **Start Simple**: Begin with a basic loop, add complexity incrementally
- **Make It Observable**: Log everything, export metrics
- **Handle Failures**: Components will fail - design for resilience
- **Test Thoroughly**: Orchestration bugs can cause significant issues
- **Document Decisions**: Future agents need to understand the architecture

---

**Remember**: You are building the **"brain"** of the system. It must be **reliable, observable, and maintainable**. Start simple, iterate, and add complexity only when needed.
