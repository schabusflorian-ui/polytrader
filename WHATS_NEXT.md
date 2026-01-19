# What's Next - Action Plan 🚀

## Current Status ✅

You now have a **complete expert metrics system** with:
- ✅ 6 database tables + 4 materialized views
- ✅ Automatic metric calculation on every OHLCV bar
- ✅ 5 repository classes for CRUD operations
- ✅ Expert metrics integration service
- ✅ Periodic update script

**All infrastructure is READY.** Now we need to connect it to your trading logic.

---

## Priority 1: Test & Setup (15 minutes) ⭐

### A. Test the Update Script
```bash
# Test each component
cd /Users/florianschabus/polytrader

# Test view refresh (already works!)
python3 scripts/update_expert_metrics.py --views

# Test all (when ready)
python3 scripts/update_expert_metrics.py --all
```

### B. Set Up Cron Job for Hourly Maintenance
```bash
# Edit crontab
crontab -e

# Add this line (refreshes views, updates correlations hourly):
0 * * * * cd /Users/florianschabus/polytrader && /usr/bin/python3 scripts/update_expert_metrics.py --all >> /tmp/expert_metrics_update.log 2>&1

# Verify it's scheduled
crontab -l
```

### C. Verify Current Data Collection is Working
```bash
# Check if OHLCV bars are being created
psql $DATABASE_URL -c "SELECT COUNT(*), MAX(timestamp) FROM ohlcv_bars;"

# Check if metrics are being calculated
psql $DATABASE_URL -c "SELECT COUNT(*), MAX(created_at) FROM market_metrics;"

# Should see recent timestamps (within last hour)
```

---

## Priority 2: Integrate with Agent 11 (Position Sizing) ⭐⭐

### **File to Modify**: `src/polytrader/risk/polymarket/kelly/correlation_estimator.py`

You already have `CorrelationEstimator` implemented. Now connect it to the expert metrics system:

### **Change 1: Use Portfolio Correlation Repository**

**Location**: Line ~80-100 in `correlation_estimator.py`

**Current (Estimated)**:
```python
def estimate_correlation_matrix(
    self, active_bets: list[ActiveBet], markets: dict[str, Market]
) -> CorrelationMatrix:
    # ... current logic estimates correlations from scratch ...
```

**New (Using Expert Metrics)**:
```python
def estimate_correlation_matrix(
    self, active_bets: list[ActiveBet], markets: dict[str, Market]
) -> CorrelationMatrix:
    """Estimate correlation matrix using expert metrics system."""
    
    # NEW: Try to get pre-calculated correlations first
    if self.database:
        from polytrader.data.storage.repositories.expert_repositories import (
            PortfolioCorrelationRepository
        )
        
        with self.database.session() as session:
            corr_repo = PortfolioCorrelationRepository(session)
            
            # Get recent correlations (last 24 hours)
            recent_correlations = corr_repo.get_recent_correlations(hours=24)
            
            if recent_correlations:
                # Build matrix from database correlations
                return self._build_matrix_from_db(
                    active_bets, recent_correlations
                )
    
    # FALLBACK: Use existing logic if no DB data
    # ... keep existing correlation calculation code ...
```

### **Change 2: Store Calculated Correlations**

**Add after calculating correlations**:
```python
# After calculating correlation matrix, store in database
if self.database:
    from polytrader.data.storage.repositories.expert_repositories import (
        PortfolioCorrelationRepository
    )
    
    with self.database.session() as session:
        corr_repo = PortfolioCorrelationRepository(session)
        
        # Store each pairwise correlation
        for i, bet1_id in enumerate(bet_ids):
            for j, bet2_id in enumerate(bet_ids):
                if i < j:  # Only store upper triangle
                    corr_repo.create_correlation({
                        'position_id_1': bet1_id,
                        'position_id_2': bet2_id,
                        'correlation': float(corr_matrix[i, j]),
                        'calculation_timestamp': datetime.utcnow(),
                        'lookback_hours': self.config.correlation_lookback_hours,
                        'n_observations': n_observations,
                    })
        
        session.commit()
```

### **Change 3: Use Kelly Fraction from Metrics**

**File to Modify**: Where you calculate Kelly bet sizes

**Add**:
```python
def calculate_bet_size(self, market_id: str, outcome_id: str, edge: float) -> float:
    """Calculate bet size using expert metrics."""
    
    # NEW: Read pre-calculated Kelly fraction from database
    if self.database:
        from polytrader.data.storage.repositories.metrics_repository import (
            MarketMetricsRepository
        )
        
        with self.database.session() as session:
            metrics_repo = MarketMetricsRepository(session)
            
            # Get latest metrics
            metrics = metrics_repo.get_latest(
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe='1h'
            )
            
            if metrics and metrics.kelly_fraction:
                # Use pre-calculated Kelly fraction
                kelly = float(metrics.kelly_fraction)
                
                # Apply safety factor (quarter Kelly)
                return kelly * 0.25 * self.bankroll
    
    # FALLBACK: Calculate Kelly manually
    # ... existing logic ...
```

---

## Priority 3: Integrate with Agent 12 (Strategy Selection) ⭐⭐

### **Files to Check**:
- `src/polytrader/analytics/ic_calculator.py`
- `src/polytrader/analytics/factors/factor_calculator.py`

### **Integration Point 1: Strategy Approval Gate**

**Add calibration check before enabling strategies**:

```python
def should_enable_strategy(self, strategy_name: str) -> tuple[bool, str]:
    """Check if strategy passes expert criteria."""
    
    from polytrader.data.storage import get_database
    from polytrader.data.storage.repositories.expert_repositories import (
        CalibrationRepository,
        BetResultsRepository
    )
    
    db = get_database()
    with db.session() as session:
        calib_repo = CalibrationRepository(session)
        results_repo = BetResultsRepository(session)
        
        # 1. Check Jim Simons criteria (calibration)
        latest_calib = calib_repo.get_latest_calibration(strategy_name)
        
        if not latest_calib:
            return False, "No calibration data"
        
        if not latest_calib.simons_approved:
            return False, f"Poor calibration: Brier={latest_calib.brier_score:.3f}"
        
        # 2. Check Professional Gamblers criteria (performance)
        perf = results_repo.get_performance_summary(strategy_name)
        
        if not perf['has_data']:
            return False, "No performance data"
        
        if perf['total_bets'] < 100:
            return False, f"Insufficient bets: {perf['total_bets']}/100"
        
        if perf['win_rate'] < 52:
            return False, f"Low win rate: {perf['win_rate']:.1f}%"
        
        if perf['profit_factor'] < 1.5:
            return False, f"Low profit factor: {perf['profit_factor']:.2f}"
        
        # 3. Check Ed Thorp criteria (CLV)
        from polytrader.data.storage.repositories.expert_repositories import (
            CLVTrackingRepository
        )
        clv_repo = CLVTrackingRepository(session)
        clv_summary = clv_repo.get_clv_summary(strategy_name=strategy_name, days=30)
        
        if clv_summary['total_bets'] < 100:
            return False, f"Insufficient CLV data: {clv_summary['total_bets']}/100"
        
        if clv_summary['avg_clv'] <= 0:
            return False, f"Negative CLV: {clv_summary['avg_clv']:.4f}"
        
        # ✅ ALL CHECKS PASSED
        return True, "All expert criteria met"
```

### **Integration Point 2: Track Strategy Predictions**

**Add to your signal generation code**:

```python
def generate_signal(self, market_id: str, outcome_id: str) -> Signal:
    """Generate trading signal with prediction tracking."""
    
    # ... existing signal generation ...
    
    predicted_probability = self.calculate_probability(...)
    
    # NEW: Track prediction for calibration
    from polytrader.data.metrics.expert_integration import get_expert_metrics_integration
    from polytrader.data.storage import get_database
    
    db = get_database()
    with db.session() as session:
        integration = get_expert_metrics_integration(session)
        
        integration.on_strategy_prediction(
            strategy_name=self.strategy_name,
            market_id=market_id,
            outcome_id=outcome_id,
            predicted_probability=predicted_probability,
            category=market.category
        )
        
        session.commit()
    
    return signal
```

---

## Priority 4: Integrate with Order Execution ⭐⭐⭐

### **File to Find**: Order execution / bet placement logic

### **Add Transaction Cost Check**:

```python
def place_order(self, market_id: str, outcome_id: str, size: float, price: float):
    """Place order with transaction cost validation."""
    
    # 1. Calculate transaction costs
    from polytrader.data.metrics.transaction_costs import TransactionCostModel
    
    cost_model = TransactionCostModel()
    
    # Get current orderbook
    bid, ask = self.get_best_bid_ask(market_id, outcome_id)
    market_depth = self.get_market_depth(market_id, outcome_id)
    volatility = self.get_recent_volatility(market_id, outcome_id)
    
    # Calculate all-in costs
    costs = cost_model.calculate_total_friction(
        trade_size=size,
        bid=bid,
        ask=ask,
        market_depth=market_depth,
        volatility=volatility,
        side='buy'
    )
    
    # 2. Check if edge covers costs
    gross_edge = self.calculate_edge(market_id, outcome_id)
    net_edge = gross_edge - costs['total_friction_rate']
    
    if net_edge <= 0:
        logger.warning(
            "trade_skipped_negative_net_edge",
            market_id=market_id[:16],
            gross_edge=gross_edge,
            costs=costs['total_friction_rate'],
            net_edge=net_edge
        )
        return None  # Skip trade
    
    # 3. Place order
    order = self._execute_order(...)
    
    # 4. Track bet for CLV + performance
    from polytrader.data.metrics.expert_integration import get_expert_metrics_integration
    from polytrader.data.storage import get_database
    
    db = get_database()
    with db.session() as session:
        integration = get_expert_metrics_integration(session)
        
        integration.on_bet_placed(
            bet_id=order.id,
            market_id=market_id,
            outcome_id=outcome_id,
            bet_price=price,
            bet_size=size,
            side='buy',
            strategy_name=self.strategy_name,
            category=market.category
        )
        
        session.commit()
    
    return order
```

---

## Priority 5: Add Market Close/Resolution Handlers ⭐

### **Create Event Handlers**:

```python
# File: src/polytrader/data/ingestion/market_events.py

from polytrader.data.metrics.expert_integration import get_expert_metrics_integration
from polytrader.data.storage import get_database

def on_market_closed(market_id: str, closing_price: float):
    """Handle market close event - calculate CLV."""
    db = get_database()
    with db.session() as session:
        integration = get_expert_metrics_integration(session)
        integration.on_market_closed(market_id, closing_price)
        session.commit()

def on_market_resolved(market_id: str, outcome_id: str, resolved_outcome: bool):
    """Handle market resolution - update performance + calibration."""
    db = get_database()
    with db.session() as session:
        integration = get_expert_metrics_integration(session)
        integration.on_market_resolved(market_id, outcome_id, resolved_outcome)
        session.commit()
```

**Add to market discovery service**:
```python
# In src/polytrader/data/ingestion/market_discovery.py

def sync_market_status(self, market_id: str):
    """Sync market status and trigger events."""
    market = self.fetch_market(market_id)
    
    if market.status == 'closed':
        # Market closed - calculate CLV
        closing_price = market.outcomes[0].price  # Get closing price
        on_market_closed(market.id, closing_price)
    
    elif market.status == 'resolved':
        # Market resolved - update performance
        for outcome in market.outcomes:
            if outcome.resolved:
                on_market_resolved(
                    market.id,
                    outcome.id,
                    outcome.resolved_price == 1.0
                )
```

---

## Priority 6: Monitoring & Dashboards ⭐

### **Quick SQL Queries for Monitoring**:

```bash
# Save as: scripts/check_expert_metrics.sh

#!/bin/bash
export DATABASE_URL="postgresql://polytrader:fuz64AUp64x5rAK0c12FLLz5UiqKPnsu74bJTeXK0B8=@localhost:5432/polytrader"

echo "=== CLV Summary ==="
psql $DATABASE_URL -c "
SELECT strategy_name, 
       COUNT(*) as bets,
       AVG(clv) as avg_clv,
       AVG(CASE WHEN positive_clv THEN 1.0 ELSE 0.0 END) * 100 as pct_positive
FROM bet_clv_tracking
WHERE timestamp > NOW() - INTERVAL '30 days'
GROUP BY strategy_name;
"

echo ""
echo "=== Performance Summary ==="
psql $DATABASE_URL -c "SELECT * FROM performance_by_strategy;"

echo ""
echo "=== Strategy Calibration ==="
psql $DATABASE_URL -c "
SELECT strategy_name, brier_score, simons_approved, n_predictions
FROM strategy_calibration
WHERE calculation_date > NOW() - INTERVAL '7 days'
ORDER BY brier_score;
"

echo ""
echo "=== Portfolio Risk ==="
psql $DATABASE_URL -c "SELECT * FROM portfolio_risk_summary;"
```

```bash
chmod +x scripts/check_expert_metrics.sh
./scripts/check_expert_metrics.sh
```

---

## Priority 7: Testing with Real Data ⭐

### **Test Workflow**:

1. **Let data collect for 24 hours** with the new integration
2. **Run checks**:
   ```bash
   # Check data is being collected
   ./scripts/check_expert_metrics.sh
   
   # Check metrics are being calculated
   psql $DATABASE_URL -c "SELECT COUNT(*) FROM market_metrics WHERE created_at > NOW() - INTERVAL '1 day';"
   ```

3. **Place a test bet** (small size) and verify:
   - Bet appears in `bet_clv_tracking` (when market closes)
   - Prediction appears in `strategy_predictions`
   - Performance updates when market resolves

4. **Monitor for 1 week**, then evaluate:
   - Are strategies being approved/rejected correctly?
   - Is CLV positive?
   - Are transaction costs reducing bad trades?

---

## Summary: Your To-Do List

### Today (1 hour):
- [ ] Set up cron job for hourly updates
- [ ] Run `./scripts/check_expert_metrics.sh` to see current status
- [ ] Verify OHLCV bars are creating metrics automatically

### This Week (4-6 hours):
- [ ] Integrate `CorrelationEstimator` with `PortfolioCorrelationRepository`
- [ ] Add strategy approval gate to Agent 12
- [ ] Add transaction cost check to order execution
- [ ] Add bet tracking on order placement

### Next Week (2-4 hours):
- [ ] Add market close/resolution handlers
- [ ] Test with real bets (small sizes)
- [ ] Monitor metrics accumulation
- [ ] Tune approval thresholds based on data

---

## Files to Focus On

**Priority Order**:
1. `src/polytrader/risk/polymarket/kelly/correlation_estimator.py` - Connect to portfolio correlations
2. `src/polytrader/analytics/ic_calculator.py` or similar - Add strategy approval gate
3. Order execution file (find where orders are placed) - Add transaction costs + bet tracking
4. `src/polytrader/data/ingestion/market_discovery.py` - Add market event handlers

**Helper Scripts**:
- `scripts/update_expert_metrics.py` - Already works!
- `scripts/check_expert_metrics.sh` - Create this for monitoring

---

## Questions to Answer

1. **Where is your order execution code?** (Need to add bet tracking there)
2. **Where do you currently calculate bet sizes?** (Need to use kelly_fraction from metrics)
3. **Where is your strategy selection logic?** (Need to add approval gate)

Once you answer these, I can provide exact line-by-line integration code!

---

**Status**: ✅ Infrastructure complete, ready for integration  
**Next**: Choose Priority 1-2 and let's start integrating!
