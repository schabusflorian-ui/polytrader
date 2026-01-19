# Account System Testing & Improvements for Professional Bettors

## Overview

This document outlines comprehensive testing strategies and improvements needed to make the account/bankroll system production-ready for professional bettors.

## Professional Bettor Requirements

### Critical Requirements
1. **Accuracy**: Zero tolerance for balance errors
2. **Audit Trail**: Complete transaction history
3. **Real-time Monitoring**: Live account state visibility
4. **Risk Controls**: Hard limits and circuit breakers
5. **Multi-Account Support**: Separate accounts for different strategies/capital
6. **Reconciliation**: Daily balance reconciliation
7. **Performance Metrics**: Detailed P&L attribution
8. **Compliance**: Regulatory reporting capabilities

## Testing Strategy

### 1. Unit Tests

**File**: `tests/unit/test_account_service.py`

```python
class TestAccountService:
    """Unit tests for AccountService."""
    
    def test_get_account_exists(self):
        """Test getting existing account."""
    
    def test_get_account_not_found(self):
        """Test getting non-existent account raises error."""
    
    def test_initialize_account_new(self):
        """Test initializing new account."""
    
    def test_initialize_account_existing(self):
        """Test initializing existing account returns it."""
    
    def test_update_cash_buy_order(self):
        """Test cash debit on BUY order."""
        # Initial: $10,000 cash
        # BUY: 100 shares @ $0.50 + $2.50 fee = $52.50
        # Expected: $9,947.50 cash
    
    def test_update_cash_sell_order(self):
        """Test cash credit on SELL order."""
        # Initial: $10,000 cash
        # SELL: 100 shares @ $0.50 - $2.50 fee = $47.50
        # Expected: $10,047.50 cash
    
    def test_update_cash_negative_balance(self):
        """Test handling negative cash balance (should warn)."""
    
    def test_calculate_equity_no_positions(self):
        """Test equity calculation with no positions."""
        # Equity = cash
    
    def test_calculate_equity_with_positions(self):
        """Test equity calculation with positions."""
        # Equity = cash + sum(position_value)
        # Position: 100 tokens @ $0.60 = $60
        # Cash: $9,940
        # Expected equity: $10,000
    
    def test_calculate_equity_multiple_positions(self):
        """Test equity with multiple positions."""
    
    def test_resolution_settlement_winning(self):
        """Test settlement for winning position."""
        # Position: 100 tokens @ $0.50 entry
        # Resolution: $1.00 (winning)
        # Expected: +$50 P&L, +$100 cash credit
    
    def test_resolution_settlement_losing(self):
        """Test settlement for losing position."""
        # Position: 100 tokens @ $0.50 entry
        # Resolution: $0.00 (losing)
        # Expected: -$50 P&L, +$0 cash credit
    
    def test_concurrent_updates(self):
        """Test thread-safe concurrent cash updates."""
    
    def test_transaction_rollback_on_error(self):
        """Test that failed transactions don't update account."""
```

### 2. Integration Tests

**File**: `tests/integration/test_account_integration.py`

```python
class TestAccountIntegration:
    """Integration tests for account system."""
    
    def test_trade_execution_updates_account(self):
        """Test that trade execution updates account cash."""
        # 1. Initialize account: $10,000
        # 2. Execute BUY order
        # 3. Verify cash decreased
        # 4. Verify equity recalculated
    
    def test_resolution_updates_account(self):
        """Test that market resolution updates account."""
        # 1. Create position
        # 2. Resolve market
        # 3. Verify cash credited
        # 4. Verify realized_pnl updated
    
    def test_multiple_trades_maintain_balance(self):
        """Test multiple trades maintain correct balance."""
        # Execute 10 trades
        # Verify final balance = initial - sum(trade_costs)
    
    def test_partial_fills_update_correctly(self):
        """Test partial order fills update account correctly."""
    
    def test_order_cancellation_no_cash_change(self):
        """Test cancelled orders don't affect cash."""
    
    def test_equity_recalculation_after_price_update(self):
        """Test equity updates when position prices change."""
```

### 3. End-to-End Tests

**File**: `tests/integration/test_account_e2e.py`

```python
class TestAccountE2E:
    """End-to-end account system tests."""
    
    def test_full_trading_cycle(self):
        """Test complete trading cycle with account tracking."""
        # 1. Initialize account
        # 2. Discover markets
        # 3. Generate signals
        # 4. Execute trades
        # 5. Monitor positions
        # 6. Resolve markets
        # 7. Verify final account state
    
    def test_orchestrator_account_integration(self):
        """Test orchestrator uses real account equity."""
        # Verify orchestrator fetches account, not hardcoded value
    
    def test_account_persistence_across_restarts(self):
        """Test account state persists across system restarts."""
```

### 4. Stress Tests

**File**: `tests/stress/test_account_stress.py`

```python
class TestAccountStress:
    """Stress tests for account system."""
    
    def test_high_frequency_trades(self):
        """Test 1000 trades in rapid succession."""
        # Verify no race conditions
        # Verify balance accuracy
    
    def test_concurrent_resolutions(self):
        """Test multiple markets resolving simultaneously."""
    
    def test_large_position_settlement(self):
        """Test settlement of large positions."""
        # 1,000,000 tokens @ $0.50
```

### 5. Edge Case Tests

```python
def test_zero_cash_balance():
    """Test behavior with zero cash."""
    
def test_negative_cash_handling():
    """Test handling of negative cash (margin/error)."""
    
def test_very_large_amounts():
    """Test with very large account values."""
    # $10,000,000 account
    
def test_precision_rounding():
    """Test decimal precision handling."""
    
def test_missing_position_prices():
    """Test equity calculation when position price is None."""
```

## Improvements for Professional Bettors

### 1. Transaction History & Audit Trail

**New Table**: `account_transactions`

```sql
CREATE TABLE account_transactions (
    id SERIAL PRIMARY KEY,
    account_id VARCHAR(255) NOT NULL,
    transaction_type VARCHAR(50) NOT NULL, -- 'TRADE', 'RESOLUTION', 'DEPOSIT', 'WITHDRAWAL'
    amount NUMERIC(20, 8) NOT NULL,
    balance_before NUMERIC(20, 8) NOT NULL,
    balance_after NUMERIC(20, 8) NOT NULL,
    reference_id VARCHAR(255), -- order_id, trade_id, market_id
    description TEXT,
    metadata JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
```

**Implementation**:
- Log every cash/equity change
- Include before/after balances
- Link to source (order, trade, resolution)
- Support querying transaction history

### 2. Multi-Account Support

**Enhancements**:
- Support multiple accounts (strategy accounts, capital allocation)
- Account-level risk limits
- Account-level performance tracking
- Cross-account reporting

**API**:
```python
account_service.create_account(
    account_id="strategy_1",
    initial_cash=Decimal("50000"),
    risk_limits=RiskLimits(...)
)
```

### 3. Real-time Account Monitoring

**Features**:
- WebSocket updates for account changes
- Real-time equity curve
- Live P&L tracking
- Position-level P&L

**Metrics to Track**:
- Current equity
- Daily P&L
- Realized P&L
- Unrealized P&L
- Win rate
- Average win/loss
- Sharpe ratio
- Maximum drawdown

### 4. Balance Reconciliation

**Daily Reconciliation Process**:
1. Calculate expected balance from transactions
2. Compare with actual balance
3. Flag discrepancies
4. Generate reconciliation report

**Implementation**:
```python
def reconcile_account(account_id: str, date: datetime) -> ReconciliationReport:
    """Reconcile account balance for a date."""
    # Sum all transactions
    # Compare with account balance
    # Report discrepancies
```

### 5. Risk Controls & Circuit Breakers

**Account-Level Limits**:
- Maximum position size
- Maximum daily loss
- Maximum drawdown threshold
- Minimum cash reserve

**Implementation**:
```python
class AccountRiskManager:
    def check_trade_allowed(self, account_id: str, trade: Trade) -> bool:
        """Check if trade is allowed based on risk limits."""
        
    def check_daily_loss_limit(self, account_id: str) -> bool:
        """Check if daily loss limit exceeded."""
```

### 6. Performance Attribution

**Track P&L by**:
- Strategy
- Market category
- Time period
- Market condition

**Implementation**:
```python
def get_performance_attribution(
    account_id: str,
    start_date: datetime,
    end_date: datetime
) -> PerformanceReport:
    """Generate performance attribution report."""
```

### 7. Account Snapshot & Reporting

**Daily Snapshots**:
- Store account state at end of day
- Enable historical analysis
- Support backtesting validation

**Reports**:
- Daily P&L statement
- Monthly performance report
- Tax reporting (realized gains/losses)
- Risk metrics report

### 8. Enhanced Error Handling

**Improvements**:
- Transaction rollback on errors
- Idempotent operations
- Duplicate transaction detection
- Balance validation checks

### 9. Performance Optimizations

**For High-Frequency Trading**:
- Cache account balance (with TTL)
- Batch updates
- Async equity recalculation
- Database connection pooling

### 10. Compliance & Regulatory

**Features**:
- Transaction export (CSV, JSON)
- Audit log export
- Regulatory reporting templates
- Tax document generation

## Testing Checklist

### Unit Tests
- [ ] AccountService methods
- [ ] AccountRepository methods
- [ ] Cash update calculations
- [ ] Equity calculations
- [ ] Error handling

### Integration Tests
- [ ] Trade execution → account update
- [ ] Resolution → account settlement
- [ ] Multiple trades balance accuracy
- [ ] Orchestrator account integration

### End-to-End Tests
- [ ] Full trading cycle
- [ ] Account persistence
- [ ] Multi-day operations

### Stress Tests
- [ ] High-frequency trades
- [ ] Concurrent operations
- [ ] Large amounts

### Edge Cases
- [ ] Zero balance
- [ ] Negative balance
- [ ] Missing data
- [ ] Precision issues

## Implementation Priority

### Phase 1: Critical (Week 1)
1. Comprehensive unit tests
2. Integration tests
3. Transaction history table
4. Balance reconciliation

### Phase 2: Important (Week 2)
5. Multi-account support
6. Real-time monitoring
7. Risk controls
8. Performance attribution

### Phase 3: Enhancements (Week 3-4)
9. Advanced reporting
10. Compliance features
11. Performance optimizations
12. WebSocket updates

## Success Metrics

### Accuracy
- Zero balance discrepancies
- 100% transaction accuracy
- Daily reconciliation passes

### Performance
- Account updates < 10ms
- Equity calculation < 50ms
- Support 1000+ trades/day

### Reliability
- 99.9% uptime
- Zero data loss
- Complete audit trail

## Example Test Scenarios

### Scenario 1: Simple Trade
```
Initial: $10,000 cash, $10,000 equity
Action: BUY 100 tokens @ $0.50 + $2.50 fee
Expected: $9,947.50 cash, $10,000 equity (100 * $0.50 = $50 position value)
```

### Scenario 2: Resolution Win
```
Position: 100 tokens @ $0.50 entry
Resolution: $1.00 (winning)
Expected: +$50 realized P&L, +$100 cash credit
```

### Scenario 3: Multiple Trades
```
Initial: $10,000
Trade 1: BUY 100 @ $0.50 = -$52.50
Trade 2: BUY 200 @ $0.60 = -$122.40
Trade 3: SELL 50 @ $0.55 = +$27.25
Expected: $9,852.35 cash
```

### Scenario 4: Equity Recalculation
```
Cash: $9,000
Position 1: 100 tokens @ $0.50 = $50
Position 2: 200 tokens @ $0.60 = $120
Expected Equity: $9,170
```

## Monitoring & Alerts

### Key Metrics to Monitor
- Account balance changes
- Large transactions (> threshold)
- Negative cash balance
- Reconciliation failures
- Equity calculation errors

### Alert Thresholds
- Cash balance < minimum reserve
- Daily loss > limit
- Drawdown > threshold
- Transaction failure rate > 1%

## Documentation

### For Developers
- Account service API documentation
- Transaction flow diagrams
- Error handling guide
- Testing guide

### For Professional Bettors
- Account management guide
- Performance reporting guide
- Risk limits explanation
- Reconciliation process

---

**Next Steps**: Start with Phase 1 testing and transaction history implementation.
