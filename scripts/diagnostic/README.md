# Diagnostic Scripts - Usage Guide

This directory contains diagnostic tools for troubleshooting, monitoring, and validating the Polytrader system. Use these scripts to investigate issues, validate data quality, and verify system behavior before deploying changes.

**Last updated**: 2024-02-24

---

## Quick Reference

| Issue | Script to Run |
|-------|---------------|
| Signals not generating | [validate_signal_generation.py](#validate_signal_generationpy) |
| Trades not executing | [plan_trades_one_cycle.py](#plan_trades_one_cyclepy) |
| Missing orderbook data | [check_orderbook_coverage_for_signals.py](#check_orderbook_coverage_for_signalspy) |
| Factor errors | [test_signal_engine_factors.py](#test_signal_engine_factorspy) |
| Market ID issues | [count_hex_markets.py](#count_hex_marketspy) |
| Data quality concerns | [analyze_trading_data_quality.py](#analyze_trading_data_qualitypy) |

---

## Signal & Trade Validation

### validate_signal_generation.py

**Purpose**: Test end-to-end signal generation for specific markets

**When to use**:
- Signals not appearing in `signals` table
- Debugging strategy selection logic
- Verifying signal strength calculations

**Usage**:
```bash
python scripts/diagnostic/validate_signal_generation.py
```

**Output**:
- Markets loaded
- Strategies selected per market
- Signals generated with strength/direction
- Validation failures

**Common issues found**:
- Market filtered out by MarketFilter
- No strategies match market preferences
- Signals below minimum strength threshold

---

### plan_trades_one_cycle.py

**Purpose**: Simulate one complete trading cycle (signals → validation → orders)

**When to use**:
- Orders not being created from signals
- ExecutionValidator rejecting everything
- Debugging TradePlanner logic

**Usage**:
```bash
python scripts/diagnostic/plan_trades_one_cycle.py
```

**Output**:
- Account equity
- Markets processed
- Signals generated
- Orders after validation
- Rejection reasons (spread_too_wide, price_too_high, etc.)

**Common issues found**:
- ExecutionValidator thresholds too strict
- No orderbook data for validation
- EntryTimingOptimizer returning WAIT/SKIP

---

### test_signal_engine_factors.py

**Purpose**: Test factor calculation and enrichment for signals

**When to use**:
- Factor-related errors in logs
- M-034 LOW_FACTOR_COVERAGE alerts
- Debugging factor database queries

**Usage**:
```bash
python scripts/diagnostic/test_signal_engine_factors.py
```

**Output**:
- Factor cache hits/misses
- Slow factor queries (>100ms)
- Missing factor data for markets
- Factor errors with stack traces

**Common issues found**:
- OI factors missing (no open_interest data)
- Precomputed factors stale
- Factor calculation errors

---

## Data Quality & Coverage

### check_orderbook_coverage_for_signals.py

**Purpose**: Verify orderbook data exists for markets generating signals

**When to use**:
- High rejection rate due to missing orderbook
- ExecutionValidator can't validate (no snapshot data)
- Investigating data collection gaps

**Usage**:
```bash
python scripts/diagnostic/check_orderbook_coverage_for_signals.py
```

**Output**:
- Markets with signals
- Markets with recent orderbook snapshots
- Coverage percentage
- List of markets missing orderbook data

**Common issues found**:
- Orderbook streaming not enabled for market
- Market not canonicalized (hex ID)
- CLOB token_id not in outcomes table

---

### analyze_trading_data_quality.py

**Purpose**: Comprehensive data quality audit across all tables

**When to use**:
- General data quality concerns
- Before production deployment
- Monthly health check

**Usage**:
```bash
python scripts/diagnostic/analyze_trading_data_quality.py
```

**Output**:
- Row counts per table
- Data freshness (latest timestamps)
- Null/missing value counts
- Foreign key integrity issues
- Data quality score (0-100)

**Common issues found**:
- Stale data (no updates in 24h)
- Missing FK relationships
- High null percentage in critical columns

---

### check_db_data.py

**Purpose**: Quick database health check (connectivity, table counts)

**When to use**:
- Verifying database is accessible
- Quick sanity check after deployment
- Debugging connection issues

**Usage**:
```bash
python scripts/diagnostic/check_db_data.py
```

**Output**:
- Database connection status
- Table row counts
- Recent data timestamps

---

### check_railway_data_availability.py

**Purpose**: Verify all required data is available on Railway environment

**When to use**:
- After deploying to Railway
- Debugging Railway-specific issues
- Verifying data sync from local

**Usage**:
```bash
python scripts/diagnostic/check_railway_data_availability.py
```

**Output**:
- Markets, outcomes, orderbook counts
- Latest data timestamps
- Missing tables or indices

---

## Market & ID Issues

### count_hex_markets.py

**Purpose**: Count markets still using hex (condition_id) as PK

**When to use**:
- Before running canonicalization
- Investigating "market skipped hex id" log events
- Tracking canonicalization progress

**Usage**:
```bash
python scripts/diagnostic/count_hex_markets.py
```

**Output**:
- Total markets
- Markets with hex IDs (0x...)
- Markets with numeric IDs
- Percentage canonicalized

**Next steps**: Run `scripts/canonicalize_hex_markets.py` to fix

---

### list_and_optional_remove_404_markets.py

**Purpose**: Find markets that return 404 from Gamma API and optionally remove them

**When to use**:
- "market not found" errors in logs
- Data sync failures
- Cleaning up deleted markets

**Usage**:
```bash
# List only (dry run)
python scripts/diagnostic/list_and_optional_remove_404_markets.py

# Remove 404 markets
python scripts/diagnostic/list_and_optional_remove_404_markets.py --remove
```

**Output**:
- Markets tested
- Markets returning 404
- Markets removed (if --remove flag used)

**Warning**: This makes API calls for every market - rate limit aware

---

## OHLCV & Resolution

### check_ohlcv_coverage.py

**Purpose**: Verify OHLCV data coverage for active markets

**When to use**:
- Backtesting requires historical data
- Investigating proxy OHLCV gaps
- Verifying data collection health

**Usage**:
```bash
python scripts/diagnostic/check_ohlcv_coverage.py
```

**Output**:
- Markets with OHLCV data
- Date range per market
- Gaps in time series
- Coverage percentage

---

### diagnose_ohlcv_collection.py

**Purpose**: Diagnose issues with OHLCV data collection

**When to use**:
- OHLCV data not updating
- Proxy generation errors
- Debugging OHLCV pipeline

**Usage**:
```bash
python scripts/diagnostic/diagnose_ohlcv_collection.py
```

**Output**:
- Collection status per market
- Last successful fetch
- Error messages
- Proxy calculation status

---

### count_resolution_not_found.py

**Purpose**: Count markets where resolution outcome could not be determined

**When to use**:
- Resolution monitor errors
- Markets stuck in "closed" state
- Investigating resolution API issues

**Usage**:
```bash
python scripts/diagnostic/count_resolution_not_found.py
```

**Output**:
- Total closed markets
- Markets with resolution_not_found flag
- Percentage unresolved

---

### test_resolution_*.py

**Purpose**: Test resolution logic with various data sources

**Scripts**:
- `test_resolution_simulation.py` - Simulated data
- `test_resolution_with_api_data.py` - Live API data
- `test_resolution_with_real_data.py` - Historical DB data

**When to use**: Debugging resolution determination logic

---

## Orderbook & Execution

### diagnose_orderbook_failures.py

**Purpose**: Investigate orderbook collection failures

**When to use**:
- Orderbook data not updating
- "orderbook_stream_skip_*" log events
- Missing orderbook for specific markets

**Usage**:
```bash
python scripts/diagnostic/diagnose_orderbook_failures.py
```

**Output**:
- Markets with orderbook errors
- Error types (not_found, not_canonicalized, outcome_not_found)
- Suggested fixes per market

**Common issues found**:
- Market not canonicalized
- CLOB token_id mapping missing
- Orderbook streaming subscription stale

---

### populate_orderbook_skip_list.py

**Purpose**: Generate skip list for markets with persistent orderbook issues

**When to use**:
- After diagnosing orderbook failures
- Want to skip problematic markets intentionally
- Reducing log spam from known issues

**Usage**:
```bash
python scripts/diagnostic/populate_orderbook_skip_list.py
```

**Output**:
- Markets to skip
- Reason per market
- Configuration to add to skip list

---

## Strategy & Factor Testing

### test_precomputed_factors.py

**Purpose**: Test precomputed factor generation locally

**When to use**:
- Debugging factor calculation errors
- Verifying factor formulas
- Testing factor performance

**Usage**:
```bash
python scripts/diagnostic/test_precomputed_factors.py
```

**Output**:
- Factors calculated
- Calculation time per factor
- Factor values for sample markets

---

### validate_precomputed_factors_railway.py

**Purpose**: Verify precomputed factors on Railway environment

**When to use**:
- After deploying factor changes
- Investigating Railway-specific factor errors
- Verifying factor freshness in production

**Usage**:
```bash
python scripts/diagnostic/validate_precomputed_factors_railway.py
```

---

### stress_test_trading_pipeline.py

**Purpose**: Load test the trading pipeline with high volume

**When to use**:
- Before scaling up
- Testing performance improvements
- Identifying bottlenecks

**Usage**:
```bash
python scripts/diagnostic/stress_test_trading_pipeline.py
```

**Output**:
- Throughput (trades/second)
- Latency percentiles (p50, p95, p99)
- Bottlenecks identified

---

### test_market_filter.py

**Purpose**: Test MarketFilter logic in isolation

**When to use**:
- Markets being filtered unexpectedly
- Debugging filter criteria
- Testing filter performance

**Usage**:
```bash
python scripts/diagnostic/test_market_filter.py
```

**Output**:
- Markets passed vs filtered
- Filter rejection reasons
- Filter performance metrics

---

##Usage Patterns

### Daily Health Check

```bash
# Quick sanity check
python scripts/diagnostic/check_db_data.py

# Data quality audit
python scripts/diagnostic/analyze_trading_data_quality.py

# Signal pipeline check
python scripts/diagnostic/validate_signal_generation.py
```

### Debugging "No Trades"

```bash
# 1. Are signals generating?
python scripts/diagnostic/validate_signal_generation.py

# 2. Are orders being created?
python scripts/diagnostic/plan_trades_one_cycle.py

# 3. Is orderbook data available?
python scripts/diagnostic/check_orderbook_coverage_for_signals.py
```

### Pre-Deployment Checklist

```bash
# 1. Data quality
python scripts/diagnostic/analyze_trading_data_quality.py

# 2. Canonicalization status
python scripts/diagnostic/count_hex_markets.py

# 3. Factor coverage
python scripts/diagnostic/test_signal_engine_factors.py

# 4. Orderbook health
python scripts/diagnostic/diagnose_orderbook_failures.py
```

---

## Adding New Diagnostic Scripts

When adding a new diagnostic script:

1. **Name it descriptively**: `check_*`, `validate_*`, `test_*`, `diagnose_*`, `analyze_*`
2. **Add to this README**: Include purpose, usage, output, common issues
3. **Follow patterns**:
   ```python
   """One-line description.

   Usage:
       python scripts/diagnostic/my_script.py
   """
   import structlog
   logger = structlog.get_logger(__name__)

   def main():
       logger.info("script_started", script="my_script")
       # ... diagnostic logic ...
       logger.info("script_completed", results=...)

   if __name__ == "__main__":
       main()
   ```
4. **Make it idempotent**: Safe to run multiple times
5. **Add to Quick Reference**: Update table at top of README

---

## Related Documentation

- **Skip Lists**: [docs/SKIP_LISTS.md](../../docs/SKIP_LISTS.md) - All intentional skips with reasons
- **Deployment**: [docs/DEPLOYMENT_RUNBOOK.md](../../docs/DEPLOYMENT_RUNBOOK.md) - Production deployment guide
- **Audit**: [docs/audit/](../../docs/audit/) - Known issues and technical debt

---

## Getting Help

If a diagnostic script doesn't provide enough information:

1. Check [docs/SKIP_LISTS.md](../../docs/SKIP_LISTS.md) for known intentional skips
2. Search Railway logs for related log events
3. Review [docs/audit/](../../docs/audit/) for known issues
4. Run multiple diagnostic scripts in sequence (see Usage Patterns above)
