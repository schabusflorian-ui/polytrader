# Agent Backtest Troubleshooting Guide

Common issues and solutions when backtesting agent strategies.

## Data Issues

### "No OHLCV data available"

**Problem:** Database has no historical price data.

**Solutions:**
1. Check if data collection is running:
   ```bash
   ps aux | grep start_realtime_collection
   ```

2. Check database:
   ```sql
   SELECT COUNT(*) FROM ohlcv_bars;
   SELECT COUNT(DISTINCT market_id) FROM ohlcv_bars;
   ```

3. Start data collection:
   ```bash
   python scripts/start_realtime_collection.py
   ```

4. Wait for data to accumulate (30 min for ~1K bars)

### "Orderbook data not available"

**Problem:** Orderbook snapshots not collected yet.

**Solutions:**
1. Check if schema exists:
   ```sql
   SELECT COUNT(*) FROM orderbook_snapshots;
   ```

2. For Agents 04, 06: Use mid-price proxy for now
3. Start orderbook collection (if script available)
4. Alternatively: Backtest on OHLCV data only

### "Market resolutions missing"

**Problem:** No resolution data for P&L calculation.

**Solutions:**
1. Check resolution data:
   ```sql
   SELECT COUNT(*) FROM markets WHERE resolved_outcome_id IS NOT NULL;
   ```

2. Backfill resolutions:
   ```bash
   python scripts/backfill_market_resolutions.py
   ```

3. Run backtest anyway (will have limited P&L data)

## Strategy Issues

### "No trades generated"

**Problem:** Strategy not generating any signals.

**Causes:**
1. Strategy parameters too restrictive
2. No markets match strategy criteria
3. Missing data for strategy logic
4. Signal generation logic error

**Solutions:**
1. Check strategy parameters:
   ```python
   # Lower thresholds temporarily to test
   strategy.min_confidence = 0.3  # From 0.7
   strategy.min_liquidity = Decimal("100")  # From 10000
   ```

2. Check data availability:
   ```python
   # In strategy, add logging
   logger.info("markets_analyzed", count=len(markets))
   logger.info("signals_generated", count=len(signals))
   ```

3. Test strategy individually:
   ```python
   # Test signal generation
   result = strategy.analyze(market, market_data, context)
   print(f"Signals: {len(result.signals)}")
   ```

### "Strategy throws errors"

**Problem:** Strategy crashes during backtest.

**Common Causes:**
1. Missing data in `market_data`
2. Division by zero
3. Incorrect outcome IDs
4. Missing required fields

**Solutions:**
1. Add defensive checks:
   ```python
   # Check for data
   if market_data.ohlcv is None or len(market_data.ohlcv) < 20:
       return StrategyResult(...)  # Return empty

   # Check for NaN/infinity
   if pd.isna(value) or np.isinf(value):
       return StrategyResult(...)
   ```

2. Use correct outcome IDs:
   ```python
   # CORRECT
   outcome_id = market_data.all_outcomes[0].id

   # WRONG
   outcome_id = market.id  # This is market ID, not outcome ID
   ```

3. Return complete StrategyResult:
   ```python
   return StrategyResult(
       strategy_name=self.name,  # Required
       signals=signals,  # Required (can be empty list)
       confidence=0.7,  # Required
       market_conditions={},  # Required (can be empty)
       metadata={},  # Required (can be empty)
   )
   ```

## Performance Issues

### "Negative CLV (no edge)"

**Problem:** Strategy not beating closing line.

**Analysis:**
```python
from polytrader.backtest import CLVTracker

tracker = CLVTracker()
metrics = tracker.calculate_clv_metrics(result)

# Check CLV by trade
for trade in result.trades:
    if trade.clv is not None:
        print(f"{trade.trade_id}: CLV={trade.clv:.2%}")
```

**Solutions:**
1. Strategy has no edge → re-evaluate logic
2. Entry timing too early/late → optimize timing
3. Exit timing suboptimal → adjust exit rules
4. Fees eating profits → reduce trading frequency

### "Overfitting detected (score > 1.5)"

**Problem:** Strategy performs well in-sample but poorly out-of-sample.

**Analysis:**
```python
from polytrader.backtest import WalkForwardAnalyzer

analyzer = WalkForwardAnalyzer()
result = analyzer.run_walk_forward(...)

print(f"Overfitting score: {result.overfitting_score}")
print(f"Train return: ${result.avg_train_return}")
print(f"Test return: ${result.avg_test_return}")
```

**Solutions:**
1. Reduce parameter complexity:
   - Fewer parameters
   - Wider parameter ranges
   - Simpler logic

2. Use walk-forward optimization:
   - Optimize on train window only
   - Test on unseen data
   - Slide windows forward

3. Increase train/test split:
   - Longer test periods
   - More walk-forward windows
   - Cross-validation

### "Low Sharpe ratio"

**Problem:** Poor risk-adjusted returns.

**Analysis:**
- High volatility → reduce position sizes
- Frequent losses → improve signal quality
- Large drawdowns → add stop-losses

**Solutions:**
1. Enable Kelly sizing for optimal position sizing
2. Filter for higher-quality signals
3. Add risk management (stop-loss, position limits)
4. Reduce trading frequency

### "High maximum drawdown"

**Problem:** Strategy experiences large losses.

**Analysis:**
```python
# Check drawdown details
from polytrader.backtest.reporting import plot_drawdown

fig = plot_drawdown(result)
fig.savefig("drawdown_analysis.png")
```

**Solutions:**
1. Implement stop-loss rules
2. Reduce position sizes
3. Add drawdown-based position scaling
4. Diversify across uncorrelated markets

## Validation Issues

### "Insufficient sample size"

**Problem:** Not enough trades for statistical significance.

**Required:** Minimum 50 trades (or what's available in data).

**Solutions:**
1. Lower signal thresholds to get more trades
2. Test on longer time period (more data)
3. Trade more markets simultaneously
4. Accept lower confidence if sample is truly limited

### "Bias checks failed"

**Problem:** Look-ahead bias or survivorship bias detected.

**Common Biases:**

**Look-Ahead Bias:**
- Using future information in decisions
- Testing only on resolved markets
- Using information not available at trade time

**Survivorship Bias:**
- Testing only on successful markets
- Filtering based on historical outcomes
- Ignoring failed/delisted markets

**Solutions:**
1. Use only ex-ante information:
   ```python
   # CORRECT: Use current price
   if market_data.current_price > threshold:
       ...

   # WRONG: Use future resolution
   if market.is_resolved and market.winning_outcome == "YES":
       ...
   ```

2. Test on all markets:
   ```python
   # CORRECT: No filtering by outcome
   markets = data_provider.load_markets(start_date, end_date)

   # WRONG: Only successful markets
   markets = [m for m in markets if m.was_profitable]
   ```

3. Use walk-forward validation:
   - Prevents using future data
   - Tests on truly unseen data
   - Detects overfitting

## Performance Optimization

### "Backtest runs too slowly"

**Problem:** Backtest takes too long to complete.

**Solutions:**
1. Enable data caching:
   ```python
   from polytrader.backtest import DataProvider
   
   provider = DataProvider(enable_caching=True)
   ```

2. Use larger timesteps:
   ```python
   config = BacktestConfig(timestep_minutes=5)  # From 1 minute
   ```

3. Filter markets:
   ```python
   # Only test on top volume markets
   markets = markets[:100]  # Top 100 by volume
   ```

4. Use parallel execution:
   ```python
   from polytrader.backtest import ParallelBacktestExecutor
   
   executor = ParallelBacktestExecutor()
   results = executor.run_parallel_backtests(configs)
   ```

## Getting Help

### Check Documentation
1. `docs/AGENT_BACKTESTING_GUIDE.md` - This guide
2. `docs/BACKTEST_CLI_USAGE.md` - CLI reference
3. `docs/BIAS_PREVENTION_GUIDE.md` - Bias prevention
4. `docs/HISTORICAL_DATA_ACCESS_GUIDE.md` - Data access

### Check Agent-Specific Guides
1. `PROMPTS/AGENTS/AGENT_01_value_hunter.md`
2. `PROMPTS/AGENTS/AGENT_02_sentiment_trader.md`
3. `PROMPTS/AGENTS/AGENT_03_arbitrage_specialist.md`
4. `PROMPTS/AGENTS/AGENT_04_information_edge.md`
5. `PROMPTS/AGENTS/AGENT_05_timing_master.md`
6. `PROMPTS/AGENTS/AGENT_06_market_maker.md`

### Check System Status
```bash
# Verify system operational
python scripts/check_historical_data.py

# Check database
psql -d polytrader -c "SELECT COUNT(*) FROM ohlcv_bars;"
psql -d polytrader -c "SELECT COUNT(*) FROM markets WHERE resolved_outcome_id IS NOT NULL;"
```

## Quick Reference

### Essential Commands

```bash
# Validate data
python scripts/validate_backtest_data.py --agent-id <ID>

# Quick start
python scripts/agent_backtest_quickstart.py --agent-id <ID>

# Full workflow
python scripts/agent_backtest_workflow.py --agent-id <ID>

# View results
python scripts/backtest_cli.py backtest view <result_id>

# Compare strategies
python scripts/backtest_cli.py backtest compare --results id1,id2,id3
```

### Key Metrics to Track

- **Sharpe Ratio**: Risk-adjusted returns (target > 1.5)
- **Win Rate**: Percentage of winning trades (target > 50%)
- **CLV**: Closing Line Value - edge indicator (target > 0%)
- **Max Drawdown**: Largest peak-to-trough decline (target < 25%)
- **Overfitting Score**: Train vs test performance (must < 1.5)
- **Tail Index**: Tail risk measure (target < 3.0)

## Support Contacts

For unresolved issues:
- Check roadblock documents in `PROMPTS/AGENTS/`
- Review system status in root directory status files
- Check data collection status in `DATA_COLLECTION_STATUS.md`
