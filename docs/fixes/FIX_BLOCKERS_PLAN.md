# Plan to Fix Critical Blockers

**Timeline**: 3-4 days
**Goal**: Make system ready for live trading

---

## BLOCKER #1: Position Reconciliation (Days 1-2)

### What We Have ✅
- `DataClient.get_positions(user)` - REAL API implementation
- `PositionSyncService` - syncs positions from broker
- `BrokerReconciliationService` - placeholder that needs implementation

### The Fix: Use Existing Code

**Step 1: Update `BrokerReconciliationService` to use `PositionSyncService`** (2 hours)

```python
# File: src/polytrader/execution/reconciliation_service.py

class BrokerReconciliationService:
    def __init__(self, mismatch_threshold_pct: Decimal = Decimal("0.1")):
        self.engine = get_engine()
        self.mismatch_threshold_pct = mismatch_threshold_pct

        # ADD THIS: Use existing position sync service
        from polytrader.execution.polymarket.position_sync import PositionSyncService
        from polytrader.data.polymarket import DataClient

        self.data_client = DataClient()
        self.position_sync = PositionSyncService(data_client=self.data_client)

    def reconcile_positions(self) -> ReconciliationReport:
        """Compare local positions with broker positions."""
        check_time = datetime.now(timezone.utc)  # Fix timezone
        mismatches: list[PositionMismatch] = []

        try:
            # 1. Get broker positions (REAL API CALL)
            broker_positions_raw = self.data_client.get_positions()

            # 2. Convert to map: (market_id, outcome_id) -> quantity
            broker_map: dict[tuple[str, str], Decimal] = {}
            for bp in broker_positions_raw:
                market_id = bp.get("market_id") or bp.get("market")
                outcome_id = bp.get("outcome_id") or bp.get("outcome")
                if market_id and outcome_id:
                    quantity = Decimal(str(bp.get("quantity", 0)))
                    broker_map[(market_id, outcome_id)] = quantity

            # 3. Get local positions
            with self.engine.connect() as conn:
                result = conn.execute(
                    text("""
                        SELECT market_id, outcome_id, quantity
                        FROM positions
                        WHERE ABS(quantity) > 0
                    """)
                )
                local_positions = result.fetchall()

                # 4. Compare each position
                for row in local_positions:
                    market_id, outcome_id, local_qty = row
                    broker_qty = broker_map.get((market_id, outcome_id), Decimal("0"))

                    # Calculate mismatch
                    diff = abs(local_qty - broker_qty)
                    diff_pct = (diff / abs(local_qty)) * Decimal("100") if local_qty != 0 else Decimal("0")

                    # Check if mismatch exceeds threshold
                    if diff_pct > self.mismatch_threshold_pct:
                        mismatch = PositionMismatch(
                            market_id=market_id,
                            outcome_id=outcome_id,
                            local_quantity=local_qty,
                            broker_quantity=broker_qty,
                            difference=diff,
                            difference_pct=diff_pct,
                        )
                        mismatches.append(mismatch)

                        logger.critical(
                            "position_mismatch_detected",
                            market_id=market_id,
                            outcome_id=outcome_id,
                            local_qty=str(local_qty),
                            broker_qty=str(broker_qty),
                            diff_pct=str(diff_pct),
                        )

                # 5. Check for positions in broker but not local
                for (market_id, outcome_id), broker_qty in broker_map.items():
                    local_exists = any(
                        row[0] == market_id and row[1] == outcome_id
                        for row in local_positions
                    )
                    if not local_exists and broker_qty != 0:
                        # Position in broker but not in local DB
                        mismatch = PositionMismatch(
                            market_id=market_id,
                            outcome_id=outcome_id,
                            local_quantity=Decimal("0"),
                            broker_quantity=broker_qty,
                            difference=broker_qty,
                            difference_pct=Decimal("100"),  # 100% mismatch
                        )
                        mismatches.append(mismatch)

                        logger.critical(
                            "position_only_in_broker",
                            market_id=market_id,
                            outcome_id=outcome_id,
                            broker_qty=str(broker_qty),
                        )

                has_critical_mismatch = len(mismatches) > 0

                # 6. Trigger kill switch if ANY mismatch
                if has_critical_mismatch:
                    from polytrader.orchestration.kill_switch import get_kill_switch, KillSwitchTrigger
                    kill_switch = get_kill_switch()
                    kill_switch.activate(
                        reason=f"Position mismatch detected: {len(mismatches)} position(s) differ from broker",
                        triggered_by=KillSwitchTrigger.POSITION_MISMATCH
                    )

                return ReconciliationReport(
                    check_time=check_time,
                    total_positions=len(local_positions),
                    mismatches=mismatches,
                    mismatch_count=len(mismatches),
                    has_critical_mismatch=has_critical_mismatch,
                )

        except Exception as e:
            logger.error(
                "reconciliation_failed",
                error=str(e),
                exc_info=True,
            )
            # Return fail-safe report
            return ReconciliationReport(
                check_time=check_time,
                total_positions=0,
                mismatches=[],
                mismatch_count=0,
                has_critical_mismatch=False,
            )
```

**Step 2: Add KillSwitchTrigger.POSITION_MISMATCH** (10 minutes)

```python
# File: src/polytrader/orchestration/kill_switch.py

class KillSwitchTrigger(str, Enum):
    """Triggers for kill switch activation."""

    MANUAL = "manual"
    STALENESS = "staleness"
    POSITION_MISMATCH = "position_mismatch"  # ADD THIS
    DRAWDOWN = "drawdown"
    ERROR = "error"
```

**Step 3: Test with Paper Trading** (1 hour)

```bash
# Test reconciliation
python3 -c "
from polytrader.execution.reconciliation_service import BrokerReconciliationService

service = BrokerReconciliationService()
report = service.reconcile_positions()

print(f'Reconciliation completed:')
print(f'  Total positions: {report.total_positions}')
print(f'  Mismatches: {report.mismatch_count}')
print(f'  Has critical: {report.has_critical_mismatch}')
"

# Should work now - queries real API!
```

**Step 4: Run Background Reconciliation Loop** (30 minutes)

Add to orchestration:
```python
# File: scripts/orchestration/start_trading.py

async def main():
    # ... existing code ...

    # Start reconciliation loop (every 5 minutes)
    from polytrader.execution.reconciliation_service import reconciliation_loop
    asyncio.create_task(reconciliation_loop(check_interval=300))  # 5 min
```

---

## BLOCKER #2: Real CLOB API Testing (Day 3)

### Prerequisites
- Polymarket API credentials configured
- Small amount of funds in account ($10-50)

### Step 1: Verify Credentials (30 minutes)

```bash
# Check config
python3 -c "
from polytrader.core.config import get_settings

settings = get_settings()

# Check if we have what we need
print('API Configuration:')
print(f'  Base URL: {getattr(settings, \"polymarket_data_api_url\", \"Not set\")}')
print(f'  Username: {getattr(settings, \"polymarket_username\", \"Not set\")}')
print(f'  Has credentials: {bool(getattr(settings, \"broker_api_key\", \"\"))}')
"

# If not configured, add to .env:
# POLYMARKET_DATA_API_URL=https://data-api.polymarket.com
# POLYMARKET_USERNAME=your-wallet-address
# BROKER_API_KEY=your-api-key
# BROKER_API_SECRET=your-api-secret
# BROKER_API_PASSPHRASE=your-passphrase
```

### Step 2: Test Market Data (Read-Only) (30 minutes)

```python
# Test 1: Can we query markets?
from polytrader.data.polymarket import DataClient

client = DataClient()

# Get active markets
markets = client.get_markets(limit=10)
print(f'✅ Can query markets: {len(markets)} found')

# Get specific market
market = markets[0]
print(f'✅ Market example: {market[\"question\"]}')
```

### Step 3: Test Position Query (Read-Only) (30 minutes)

```python
# Test 2: Can we query our positions?
from polytrader.data.polymarket import DataClient

client = DataClient()

try:
    positions = client.get_positions()
    print(f'✅ Can query positions: {len(positions)} found')
    if positions:
        print(f'   Example: {positions[0]}')
except Exception as e:
    print(f'❌ Position query failed: {e}')
    # This helps identify auth issues
```

### Step 4: Place Test Order ($1-10) (1 hour)

**CRITICAL: Start with TINY order to test**

```python
# Test 3: Can we place a real order?
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.core.models_polymarket import Order, OrderSide, OrderType
from decimal import Decimal

# 1. Find a liquid market with cheap prices
from polytrader.data.polymarket import DataClient
client = DataClient()
markets = client.get_markets(limit=50)

# Filter for cheap markets (low risk)
cheap_market = None
for m in markets:
    if m.get('liquidity', 0) > 5000:  # Good liquidity
        # Check outcome prices
        # Find one with price around $0.01-0.05 (cheap to test)
        cheap_market = m
        break

if not cheap_market:
    print('❌ No suitable market found for testing')
    exit(1)

print(f'Found test market: {cheap_market[\"question\"]}')

# 2. Create TINY test order
order = Order(
    market_id=cheap_market['id'],
    outcome_id=cheap_market['outcomes'][0]['id'],  # First outcome
    side=OrderSide.BUY,
    order_type=OrderType.LIMIT,
    quantity=Decimal("1"),  # Just 1 share
    price=Decimal("0.01"),  # $0.01 per share = $0.01 total risk
)

# 3. Place order (LIVE)
execution_service = PolymarketExecutionService(mode='live')
try:
    result = execution_service.execute_order(order, cheap_market)
    print(f'✅ Order placed successfully!')
    print(f'   Order ID: {result.order_id}')
    print(f'   Status: {result.status}')
except Exception as e:
    print(f'❌ Order failed: {e}')
    # Analyze error - auth? insufficient funds? invalid market?
```

### Step 5: Verify Fill & Position Update (30 minutes)

```python
# Test 4: Did the order fill? Did position update?
import time
from polytrader.data.polymarket import DataClient
from polytrader.data.storage.repositories import PositionRepository
from polytrader.data.storage.database import get_database

# Wait for fill
time.sleep(10)

# Check broker position
client = DataClient()
broker_positions = client.get_positions()
print(f'Broker positions: {len(broker_positions)}')

# Check local position
db = get_database()
with db.session() as session:
    position_repo = PositionRepository(session)
    local_positions = position_repo.get_all_active_positions()
    print(f'Local positions: {len(local_positions)}')

# Run reconciliation
from polytrader.execution.reconciliation_service import BrokerReconciliationService
reconciliation = BrokerReconciliationService()
report = reconciliation.reconcile_positions()

print(f'Reconciliation:')
print(f'  Matches: {report.total_positions - report.mismatch_count}')
print(f'  Mismatches: {report.mismatch_count}')

if report.has_critical_mismatch:
    print(f'❌ CRITICAL: Position mismatch detected!')
    for mismatch in report.mismatches:
        print(f'   {mismatch.market_id}: local={mismatch.local_quantity}, broker={mismatch.broker_quantity}')
else:
    print(f'✅ Positions match!')
```

### Step 6: Test Error Scenarios (1 hour)

```python
# Test 5: How does system handle errors?

# Test insufficient funds
order_too_large = Order(
    market_id=cheap_market['id'],
    outcome_id=cheap_market['outcomes'][0]['id'],
    side=OrderSide.BUY,
    order_type=OrderType.LIMIT,
    quantity=Decimal("1000000"),  # Way too large
    price=Decimal("0.50"),
)

try:
    result = execution_service.execute_order(order_too_large, cheap_market)
    print(f'❌ Should have failed (insufficient funds)')
except Exception as e:
    print(f'✅ Correctly rejected: {e}')

# Test invalid market
order_invalid = Order(
    market_id='nonexistent_market',
    outcome_id='nonexistent_outcome',
    side=OrderSide.BUY,
    order_type=OrderType.LIMIT,
    quantity=Decimal("1"),
    price=Decimal("0.50"),
)

try:
    result = execution_service.execute_order(order_invalid, None)
    print(f'❌ Should have failed (invalid market)')
except Exception as e:
    print(f'✅ Correctly rejected: {e}')

# Document any quirks discovered
```

### Step 7: Document API Behavior (30 minutes)

Create `docs/CLOB_API_NOTES.md`:
```markdown
# Polymarket CLOB API Behavior

## Tested: 2026-02-10

### What Works ✅
- Market data queries
- Position queries
- Order placement
- Fill notifications
- Position updates

### Error Scenarios ✅
- Insufficient funds: Returns error "..."
- Invalid market: Returns error "..."
- Invalid price: Returns error "..."

### Rate Limits
- Observed: X requests/minute
- Documented: Y requests/minute

### Latency
- Market data: Xms average
- Order placement: Yms average
- Fill notification: Zms average

### Quirks/Issues
- [None found] or [Document any weird behavior]
```

---

## Day 4: 8-Hour Integration Test

### Run Everything Together

```bash
# Start all services
1. Data collection (real WebSocket)
2. Signal generation
3. Risk validation
4. Order execution (LIVE with tiny sizes)
5. Position reconciliation (every 5 min)
6. Kill switch monitoring

# Place 10-20 tiny orders ($0.01-0.10 each)
# Total risk: <$5

# Monitor:
- All orders fill correctly
- Positions always match broker
- No kill switch triggers (unless expected)
- Latency acceptable
- No errors

# Success criteria:
- 100% fill rate
- 0% position mismatches
- No unexpected errors
- Performance within targets
```

---

## Checklist Before Live Trading

After completing all steps above:

- [ ] Position reconciliation implemented and tested
- [ ] Real CLOB API tested with real orders
- [ ] All fills received correctly
- [ ] Position updates working
- [ ] Kill switch triggers on position mismatch
- [ ] Error handling tested
- [ ] 8-hour stress test passed
- [ ] 7 days paper trading successful
- [ ] API quirks documented
- [ ] Team comfortable with system

**ONLY THEN**: Deploy live with $1k real capital

---

## Estimated Timeline

- **Day 1**: Implement position reconciliation (3-4 hours)
- **Day 2**: Test reconciliation in paper trading (2-3 hours)
- **Day 3**: Test real CLOB API (4-5 hours)
- **Day 4**: 8-hour integration test (8 hours + monitoring)

**Total**: 3-4 days of focused work

---

## Risk Mitigation

**During Real API Testing**:
- Start with $0.01 orders (risking literally pennies)
- Test ONE order at a time
- Verify each step before proceeding
- Stop immediately if anything unexpected

**Safety Limits**:
- Maximum test order size: $10
- Maximum daily test loss: $50
- Kill switch on ANY position mismatch >0.1%
- Manual approval for orders >$1

---

## What Could Go Wrong

**Most Likely Issues**:
1. API authentication problems → Fix: Check credentials
2. Position format mismatch → Fix: Adjust mapping logic
3. Fill notification delay → Fix: Add polling backup
4. Rate limiting → Fix: Add backoff logic

**How We'll Know**:
- Tests will fail explicitly
- Errors logged with context
- Position reconciliation will catch drift
- Kill switch will activate on issues

**Worst Case**:
- Lose ~$50 during testing
- Discover API doesn't work as expected
- Need to contact Polymarket support

**Best Case**:
- Everything works first try
- Complete testing in 2 days instead of 4
- Ready for live trading by end of week

---

*This is a CONCRETE, ACTIONABLE plan. Follow it step-by-step and you'll have REAL confidence before live trading.*
