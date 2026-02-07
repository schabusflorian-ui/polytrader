# Trade Lifecycle Integration Guide

**Purpose**: Wire trade outcome capture into backtest engine for learning feedback loop

**Status**: Ready to implement (straightforward, ~30 minutes)

**Impact**: Enables agents to learn from trade outcomes (online + offline learning)

---

## Overview

The `TradeLifecycleManager` exists and is ready to capture trade outcomes. We just need to call it at the right points in the backtest engine when positions close.

**Files to Modify**:
- `src/polytrader/backtest/engine.py` (~40 lines to add)

---

## Implementation Steps

### Step 1: Add Imports (Line ~36)

```python
# After existing imports, add:
from polytrader.execution.trade_lifecycle import (
    PositionClosure,
    TradeMetadata,
    get_trade_lifecycle_manager,
)
```

### Step 2: Initialize Trade Lifecycle Manager (Line ~231)

In the `run` method, after `performance_tracker = StrategyPerformanceTracker()`:

```python
        performance_tracker = StrategyPerformanceTracker()
        trade_lifecycle_manager = get_trade_lifecycle_manager()  # For learning feedback

        # Store metadata for each trade (for learning when position closes)
        trade_metadata_map: dict[str, TradeMetadata] = {}  # trade_id -> metadata
```

### Step 3: Store Signal-to-Order Mapping (Line ~383)

In the signal processing loop, after `kelly_fractions_map = {}`:

```python
                orders = []
                kelly_fractions_map = {}  # Track Kelly fractions per order
                order_signal_map = {}  # Track original signal per order for learning

                for signal in aggregated_signals:
```

### Step 4: Map Order to Signal (Line ~547, after order creation)

After creating the order object (around line 547), before appending to orders:

```python
                    # ... order creation code ...

                    # Store signal mapping for learning
                    order_signal_map[id(order)] = signal

                    orders.append(order)
```

### Step 5: Create Trade Metadata (Line ~595, after trade execution)

After `trades.append(trade_record)` (around line 595):

```python
                        trades.append(trade_record)

                        # Store trade metadata for learning feedback loop
                        original_signal = order_signal_map.get(id(order))
                        if original_signal:
                            from polytrader.core.models import Signal as CoreSignal
                            from polytrader.core.types import SignalDirection

                            # Convert aggregated signal to core Signal for metadata
                            core_signal = CoreSignal(
                                market_id=original_signal.market_id or "",
                                outcome_id=original_signal.outcome_id or "",
                                direction=original_signal.direction,
                                strength=original_signal.strength,
                                source=trade_record.strategy_name or "unknown",
                            )

                            metadata = TradeMetadata(
                                strategy_name=trade_record.strategy_name or "unknown",
                                agent_name="backtest_agent",  # Or agent name from context
                                original_signal=core_signal,
                                entry_timestamp=current_time,
                                entry_price=trade.price,
                                position_size=trade.quantity,
                                market_id=trade.market_id or "",
                                outcome_id=trade.outcome_id or "",
                                regime=None,  # Could add regime detection here
                            )

                            trade_metadata_map[trade_record.trade_id] = metadata
```

### Step 6: Call on_trade_closed for SELL Trades (Line ~595, after position update)

Right after `position = self._update_position(positions, trade, market, outcome)` (around line 571):

```python
                        # Update positions
                        position = self._update_position(
                            positions, trade, market, outcome
                        )

                        # Check if position was closed by this SELL trade
                        if trade.side == OrderSide.SELL and position.quantity == 0:
                            # Position closed - notify trade lifecycle manager
                            metadata = trade_metadata_map.get(trade_record.trade_id)
                            if metadata:
                                closure = PositionClosure(
                                    metadata=metadata,
                                    exit_timestamp=current_time,
                                    exit_price=trade.price,
                                    realized_pnl=Decimal("0"),  # Will be calculated by manager
                                    was_profitable=False,  # Will be calculated
                                )

                                try:
                                    trade_lifecycle_manager.on_trade_closed(closure)
                                except Exception as e:
                                    logger.warning(
                                        "failed_to_record_trade_closure",
                                        trade_id=trade_record.trade_id,
                                        error=str(e),
                                    )
```

### Step 7: Call on_trade_closed for Market Resolutions (Line ~938)

In `_handle_market_resolution`, after updating trades with exit information (around line 951):

```python
                    trade_record.exit_time = resolution_time
                    trade_record.exit_price = resolution_price
                    # ... pnl calculation ...
                    trade_record.is_winning = pnl > 0

                    # Notify trade lifecycle manager for learning
                    metadata = trade_metadata_map.get(trade_record.trade_id)
                    if metadata:
                        closure = PositionClosure(
                            metadata=metadata,
                            exit_timestamp=resolution_time,
                            exit_price=resolution_price,
                            realized_pnl=trade_record.pnl,
                            was_profitable=trade_record.is_winning,
                        )

                        try:
                            trade_lifecycle_manager.on_trade_closed(closure)
                        except Exception as e:
                            logger.warning(
                                "failed_to_record_trade_closure",
                                trade_id=trade_record.trade_id,
                                error=str(e),
                            )
```

---

## Testing the Integration

After implementing, test with:

```bash
# Run a simple backtest
python scripts/backtest/run_single_backtest.py

# Check that trade outcomes are being captured
# Look for log messages: "trade_outcome_captured" from TradeLifecycleManager
```

---

## What This Enables

Once integrated, agents will:

1. **Online Learning**: Strategies receive trade outcomes via `BaseStrategy.update_state(outcome)`
   - Incremental state updates
   - Win rate tracking
   - Kelly fraction adjustments

2. **Offline Learning**: `LearningManager` can trigger re-optimization
   - After 100 new trades
   - After 30 days
   - After 30% performance drop

3. **Strategy Hot-Reloading**: New parameters can be loaded without restart

---

## Current Workaround

Until this is integrated, agents can still:
- Persist state manually
- Be deployed via canary
- Be monitored and retired
- Switch regimes automatically

The learning feedback loop just won't work until trade outcomes are captured.

---

## Estimated Effort

**Time**: 30 minutes
**Complexity**: Low (straightforward integration)
**Lines of Code**: ~40 lines across 4 locations
**Testing**: 10 minutes (run backtest, check logs)

---

## Notes

- The `TradeLifecycleManager` handles all the logic
- We just need to notify it when positions close
- It will call `BaseStrategy.update_state()` automatically
- Errors in learning won't break backtests (caught and logged)
- Can be added incrementally (partial integration still helps)

---

**Status**: Documentation complete, ready for implementation when needed
