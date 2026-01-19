# Orchestration Layer Implementation

## Overview

The orchestration layer is the "brain" of the Polytrader system, coordinating all components in a continuous trading loop. This document describes the implementation and usage.

## Architecture Decision: DECISION-002

**Decision**: Use **AsyncIO** as the primary concurrency model.

**Rationale**:
- Most operations are I/O-bound (API calls, database queries, WebSocket connections)
- AsyncIO provides excellent concurrency for I/O without multiprocessing complexity
- Single-threaded event loop simplifies debugging and state management
- Can wrap sync operations with `asyncio.to_thread()` when needed
- Future: CPU-intensive signal generation can run in separate processes if needed

See `ARCHITECTURE.md` for full details.

## Components

### 1. TradingOrchestrator (`trading_loop.py`)

Main orchestrator that runs the trading system continuously.

**Features**:
- Main trading loop with configurable interval
- Coordinates market discovery, signal generation, trade execution, and resolution monitoring
- Integrates with scheduled tasks
- Event-driven communication via EventBus
- Graceful startup/shutdown via LifecycleManager

**Usage**:
```python
from polytrader.orchestration import TradingOrchestrator

orchestrator = TradingOrchestrator()
await orchestrator.run()
```

### 2. TaskScheduler (`scheduler.py`)

Task scheduling using APScheduler with async support.

**Features**:
- Periodic tasks (interval-based)
- Cron-style tasks
- Async task execution
- Task management (add/remove)

**Usage**:
```python
from polytrader.orchestration import TaskScheduler

scheduler = TaskScheduler()
await scheduler.start()

# Add periodic task
scheduler.add_periodic_task(
    task_id="market_discovery",
    func=discover_markets,
    interval_seconds=300,  # 5 minutes
)
```

### 3. EventBus (`events.py`)

Simple in-memory event bus for event-driven communication.

**Features**:
- Event types: Market, Signal, Order, Position, System events
- Support for both sync and async handlers
- Event publishing/subscription
- Event counting and monitoring

**Usage**:
```python
from polytrader.orchestration import EventBus, EventType

event_bus = EventBus()

# Subscribe to events
async def handle_order_filled(event):
    print(f"Order filled: {event.data}")

event_bus.subscribe(EventType.ORDER_FILLED, handle_order_filled)

# Publish event
await event_bus.publish(
    EventType.ORDER_FILLED,
    {"order_id": "123", "quantity": 100},
    source="execution_service",
)
```

### 4. LifecycleManager (`lifecycle.py`)

Manages system lifecycle: startup, shutdown, and health checks.

**Features**:
- Startup sequence with callbacks
- Graceful shutdown with timeout
- Health check system
- System state tracking
- Uptime monitoring

**Usage**:
```python
from polytrader.orchestration import LifecycleManager

lifecycle = LifecycleManager()

# Register callbacks
lifecycle.register_startup_callback(initialize_components)
lifecycle.register_shutdown_callback(cleanup_connections)

# Startup
await lifecycle.startup()

# Health check
health = await lifecycle.check_health()
print(f"System healthy: {health['healthy']}")

# Shutdown
await lifecycle.shutdown()
```

## Trading Cycle

The main trading loop executes the following cycle:

1. **Market Discovery** (periodic, e.g., every 5 minutes)
   - Discovers new markets from Polymarket API
   - Syncs market data to database

2. **Signal Generation** (periodic, e.g., every 1 minute)
   - Filters markets based on criteria
   - Generates trading signals
   - Validates risk
   - Creates orders

3. **Order Execution** (per signal)
   - Executes planned orders
   - Updates positions
   - Records trades

4. **Resolution Monitoring** (periodic, e.g., every 10 minutes)
   - Checks market resolutions
   - Settles positions
   - Calculates realized P&L

5. **Health Checks** (periodic, e.g., every 60 seconds)
   - Monitors component health
   - Checks database connectivity
   - Reports system status

## Configuration

Orchestration settings in `Settings` class:

```python
# Trading loop
trading_loop_interval_seconds: int = 10  # Main loop interval

# Task intervals
market_discovery_interval_minutes: int = 5
signal_generation_interval_minutes: int = 1
resolution_monitoring_interval_minutes: int = 10
health_check_interval_seconds: int = 60

# Circuit breakers
circuit_breaker_failure_threshold: int = 5
circuit_breaker_timeout_seconds: int = 60

# Concurrency
max_concurrent_tasks: int = 10
```

## Running the System

### Command Line

```bash
# Run the trading system
python scripts/run_trader.py
```

### Programmatic

```python
import asyncio
from polytrader.orchestration import TradingOrchestrator

async def main():
    orchestrator = TradingOrchestrator()
    await orchestrator.run()

if __name__ == "__main__":
    asyncio.run(main())
```

### Signal Handling

The system handles SIGINT and SIGTERM for graceful shutdown:
- Stops accepting new tasks
- Finishes current operations
- Closes connections
- Saves state

## Event Flow

```
Market Discovery → MARKET_DISCOVERED event
    ↓
Signal Generation → SIGNAL_GENERATED event
    ↓
Order Creation → ORDER_CREATED event
    ↓
Order Execution → ORDER_SUBMITTED → ORDER_FILLED events
    ↓
Position Update → POSITION_OPENED/POSITION_UPDATED events
    ↓
Resolution → MARKET_RESOLVED → POSITION_CLOSED events
```

## Error Handling

- **Circuit Breakers**: Protect against failing components
- **Retry Logic**: Automatic retries with exponential backoff
- **Graceful Degradation**: Continue with other components if one fails
- **Error Events**: Publish ERROR events for monitoring

## Monitoring

### State

Get orchestrator state:
```python
state = orchestrator.get_state()
# Returns: running, intervals, last execution times, task counts, etc.
```

### Health

Check system health:
```python
health = await lifecycle.check_health()
# Returns: state, uptime, health check results
```

### Events

Monitor event count:
```python
count = event_bus.get_event_count()
```

## Testing

### Unit Tests

Test individual components:
```python
# Test scheduler
scheduler = TaskScheduler()
await scheduler.start()
scheduler.add_periodic_task("test", test_func, 60)
await scheduler.stop()
```

### Integration Tests

Test full orchestration:
```python
orchestrator = TradingOrchestrator()
# Mock services
# Run for short period
# Verify state
```

## Future Enhancements

1. **Distributed Deployment**: Use Redis pub/sub for event bus
2. **Message Queue**: Add RabbitMQ/Kafka for reliable message delivery
3. **CPU-Intensive Tasks**: Use ProcessPoolExecutor for signal generation
4. **Metrics Export**: Export Prometheus metrics
5. **Web Dashboard**: Real-time monitoring dashboard

## Dependencies

- `apscheduler>=3.10.0`: Task scheduling
- `asyncio`: Built-in async support
- All existing Polytrader components

## Files

- `src/polytrader/orchestration/__init__.py`: Module exports
- `src/polytrader/orchestration/trading_loop.py`: Main orchestrator
- `src/polytrader/orchestration/scheduler.py`: Task scheduler
- `src/polytrader/orchestration/events.py`: Event bus
- `src/polytrader/orchestration/lifecycle.py`: Lifecycle management
- `scripts/run_trader.py`: Main entry point

## Status

✅ **Complete**: All core orchestration components implemented
✅ **Tested**: Basic functionality verified
✅ **Documented**: This document and inline documentation
✅ **Production Ready**: Ready for deployment (with monitoring)

---

**Last Updated**: 2024-01-20
