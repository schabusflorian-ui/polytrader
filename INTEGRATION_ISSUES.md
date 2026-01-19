# Integration Issues & Quick Fixes

## 🔴 Critical Issues (Fix Immediately)

### 1. Risk Manager Exposure Calculation Returns 0
**File**: `src/polytrader/risk/polymarket/risk_manager.py`
**Lines**: 272-298

**Problem**: `_calculate_market_exposure()` and `_calculate_category_exposure()` return hardcoded `Decimal("0")`, breaking risk limit checks.

**Fix**:
```python
def _calculate_market_exposure(self, market_id: str) -> Decimal:
    """Calculate total exposure for a market."""
    with self.database.session() as session:
        from polytrader.data.storage.models import PositionModel
        
        positions = session.query(PositionModel).filter(
            PositionModel.market_id == market_id
        ).all()
        
        total = Decimal("0")
        for pos in positions:
            price = pos.current_price or pos.entry_price or Decimal("0")
            total += abs(pos.quantity * price)
        return total

def _calculate_category_exposure(self, category: str) -> Decimal:
    """Calculate total exposure for a category."""
    with self.database.session() as session:
        from polytrader.data.storage.models import PositionModel, MarketModel
        
        positions = session.query(PositionModel).join(
            MarketModel, PositionModel.market_id == MarketModel.id
        ).filter(MarketModel.category == category).all()
        
        total = Decimal("0")
        for pos in positions:
            price = pos.current_price or pos.entry_price or Decimal("0")
            total += abs(pos.quantity * price)
        return total
```

### 2. Missing Position Query by Market ID
**File**: `src/polytrader/data/storage/repositories.py`
**Problem**: `PositionRepository.get()` doesn't efficiently query by market_id alone.

**Fix**: Add method:
```python
def get_by_market(self, market_id: str) -> list[PositionModel]:
    """Get all positions for a market."""
    return self.session.query(PositionModel).filter(
        PositionModel.market_id == market_id
    ).all()
```

### 3. JSONB Storage Issue
**File**: `src/polytrader/data/storage/repositories.py`
**Lines**: 269, 327

**Problem**: Storing JSONB as JSON string instead of native JSONB.

**Fix**:
```python
# Change from:
bids=json.dumps(snapshot.bids) if snapshot.bids else None,

# To:
bids=snapshot.bids if snapshot.bids else None,  # SQLAlchemy handles JSONB automatically
```

## ⚠️ High Priority Issues

### 4. No Retry Logic in API Clients
**Files**: All API clients

**Problem**: API calls fail immediately on network errors.

**Fix**: Add retry decorator:
```python
from tenacity import retry, stop_after_attempt, wait_exponential

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
def get_markets(self, ...):
    # Existing implementation
```

### 5. WebSocket No Reconnection
**File**: `src/polytrader/data/polymarket/websocket_client.py`

**Problem**: WebSocket disconnects are not handled.

**Fix**: Add reconnection logic in `listen()` method.

### 6. Orderbook Deduplication Missing
**File**: `src/polytrader/data/ingestion/orderbook_ingestion.py`

**Problem**: Duplicate snapshots may be stored.

**Fix**: Check for existing snapshot before insert:
```python
def ingest_snapshot(self, market_id: str, outcome_id: str) -> bool:
    # Check if snapshot already exists for this timestamp
    existing = repo.get_recent(market_id, outcome_id, limit=1, since=timestamp - timedelta(seconds=1))
    if existing:
        return False  # Skip duplicate
    # ... rest of implementation
```

## 📋 Medium Priority Issues

### 7. Missing Database Indexes
**Problem**: Queries for positions by market_id are slow.

**Fix**: Add to migration:
```sql
CREATE INDEX IF NOT EXISTS idx_positions_market_id ON positions(market_id);
CREATE INDEX IF NOT EXISTS idx_positions_category ON markets(category);
```

### 8. No Bulk Update Methods
**File**: `src/polytrader/data/storage/repositories.py`

**Problem**: Updating multiple outcomes requires multiple queries.

**Fix**: Add bulk update method to `OutcomeRepository`.

### 9. Missing Error Context
**Problem**: Errors don't include enough context for debugging.

**Fix**: Add structured error logging with context.

## 🔧 Quick Wins

1. **Add connection health check** to Database class
2. **Add request ID tracking** for API calls
3. **Add query performance logging** for slow queries
4. **Add data validation** before database writes
5. **Add integration test fixtures** for common scenarios

## 📊 Test Coverage Gaps

1. **API client error handling** - No tests for network failures
2. **Repository edge cases** - No tests for empty results
3. **Risk manager calculations** - No tests for exposure limits
4. **Signal generation** - No tests for insufficient data
5. **Order execution** - No tests for partial fills

## 🚀 Performance Improvements

1. **Add query result caching** for frequently accessed markets
2. **Optimize bulk inserts** using `bulk_insert_mappings()`
3. **Add connection pooling** monitoring
4. **Implement pagination** for large result sets
5. **Add database query logging** for slow queries

## Next Steps

1. Fix critical issues (#1, #2, #3) immediately
2. Add retry logic to API clients
3. Implement WebSocket reconnection
4. Add missing database indexes
5. Create integration test fixtures

See `docs/INTEGRATION_ANALYSIS.md` for detailed analysis.
