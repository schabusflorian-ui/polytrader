# Agent 04 (Information Edge) Data Foundation

Agent 4 strategies depend on factor data from specific tables. Until these tables are populated, strategies use fallback values and should **not** treat those as strong signals (see data-quality gates in each strategy).

## Canonical schema: whale_position_snapshots

The table uses the **normalized** schema (one row per position per snapshot). Columns: `id`, `snapshot_timestamp`, `trader_address`, `market_id`, `outcome_id`, `shares`, `entry_price`, `current_price`, `position_value_usd`, `unrealized_pnl`, `trader_tier`, `market_title`, `outcome_title`, `created_at`. See ARCHITECTURE.md DECISION-002b.

## Required Tables and Pipelines

| Table | Purpose | How to Populate |
|-------|---------|-----------------|
| **whale_position_snapshots** | Whale positions for historical accuracy and activity | Run whale tracking service (see below) |
| **market_flow_metrics** | Flow imbalance for Information Flow and Predictive Order Flow | Run flow metrics calculation |
| **trader_performance_history** | Whale quality scoring, win rates, composite scores | Run trader performance calculation |
| **trader_profiles** / **trader_market_activity** | Smart money and whale activity factors (FactorCalculator) | Populated by whale/trader pipelines |

## Scripts to Run (in order)

### One-shot: run all Agent 04 pipelines

From project root, run flow metrics, whale snapshots, and trader performance in sequence:

```bash
python scripts/run_agent04_data_pipelines.py
# Options:
#   --skip-flow          Skip flow metrics
#   --skip-whale         Skip whale position snapshots
#   --skip-performance  Skip trader performance
#   --dry-run           Pass --dry-run where supported
```

### Step-by-step

1. **Initialize trader tables** (if not already done):
   ```bash
   python scripts/core/start/init_trader_tables.py
   ```

2. **Start whale tracking** (populates whale_position_snapshots and supports factor calculation):
   ```bash
   python scripts/core/start/start_whale_tracking.py
   ```
   - Configure whale addresses in `config/whale_addresses.txt` (optional; otherwise uses curated whales).
   - This service runs flow metrics, whale snapshots, and trader performance on schedules (flow every 5 min, whale every 6 h, performance daily at midnight).

3. **Standalone whale position snapshots** (one-shot):
   ```bash
   python scripts/analysis/run_whale_position_snapshots.py
   python scripts/analysis/run_whale_position_snapshots.py --dry-run
   ```
   Uses the app's WhalePositionMonitor; addresses from `config/whale_addresses.txt` or curated list.

4. **Standalone flow metrics** (OHLCV-based when order flow data is limited):
   ```bash
   python scripts/analysis/calculate_flow_metrics_from_ohlcv.py --top-n 100 --interval 5 --lookback 1
   python scripts/analysis/calculate_flow_metrics_from_ohlcv.py --dry-run
   ```

5. **Standalone trader performance**:
   ```bash
   python scripts/analysis/calculate_trader_performance.py
   ```
   Uses `DATABASE_URL` from env when set (PostgreSQL); otherwise SQLite at project root. Supports `--dry-run`, `--date`, `--min-trades`.

## Backfill vs live collection

| Pipeline | Backfill? | Notes |
|----------|-----------|--------|
| **Whale position snapshots** | **Live only** | `DataClient.get_user_positions()` returns **current** positions. There is no “as-of date” in the Polymarket positions API used here, so whale snapshots are point-in-time “now” only. To backfill you would need a source of historical whale positions (e.g. Subgraph historical positions/trades, if available) and a separate backfill script. |
| **Trader performance** | **Partial** | `calculate_trader_performance.py --date YYYY-MM-DD` writes a row into `trader_performance_history` for that date, but it reads from **current** `trader_profiles` (aggregated stats). So “backfilling” past dates with `--date` uses today’s profile data for every date, which is **not** true historical backfill. True backfill would require building **as-of-date** trader profiles from the `trades` table (e.g. TraderProfiler over trades up to each date), then running performance for that date. Not implemented today. |
| **Flow metrics** | **From OHLCV only** | Flow is computed from **OHLCV bars in the DB** with a fixed lookback (e.g. last 24h). The script always uses “now” as the end of the window. To backfill you would need to run flow for **past windows** (e.g. for each day, compute flow for that day’s bars). The script does not support `--as-of` or `--start-date`/`--end-date`; adding those would allow historical flow backfill from existing OHLCV data. |

**Summary:** Use the current pipelines for **live (or scheduled) collection**. For **backfill**:

- **Whale:** Only by adding a historical source (e.g. Subgraph history) and a dedicated backfill script.
- **Trader performance:** Either accept “current profiles, past dates” via `--date`, or implement as-of-date profile building from `trades` and then run performance per date.
- **Flow:** Add an as-of date (or date range) to the flow script and run it over past OHLCV windows; no new data source needed if OHLCV is already backfilled.

## Trader performance and DB consistency

- **trader_performance_history** can be populated by either:
  - **PerformanceRanker** in the trading loop (`_save_trader_performance_history`, daily), or
  - **calculate_trader_performance.py** run on a schedule (e.g. from `start_whale_tracking.py` or cron).
- Use **one** of these paths and the **same database** for both the app and scripts: set `DATABASE_URL` so that the trading loop and `calculate_trader_performance.py` write to the same DB. If you use SQLite without `DATABASE_URL`, the script uses `polytrader.db` at project root; ensure `init_trader_tables.py` is run against that same DB (or set `DATABASE_URL` to a single path) so tables and data are consistent.

## FactorCalculator Behavior

- **smart_money_factor**: From `trader_profiles` + `trader_market_activity`. Returns `0.2` when no smart-money traders; `None` on exception (strategies then use data-quality gate).
- **whale_activity_factor**: From same tables. Returns `0.0` when no whales; `None` on exception.
- **quality_factor**: From resolution quality tracker.

Until whale and flow data exist, Agent 4 strategies are configured to return **no_signal** when critical factors are missing (see data-quality gate in each strategy), so they do not fire on fallback values alone.

## Competition and bias discipline

Agent 4 strategies must satisfy competition and bias checks to avoid disqualification:

- **Ex-ante filters only**: All four strategies use only information available at decision time (current liquidity, volume, factor scores from current data). No historical performance filters, no future outcomes, no look-ahead.
- **Minimum sample**: Competition requires at least **50 trades** and **90 days** of data for a valid backtest. Ensure backtest windows and market selection allow Agent 4 to meet this when data is present.
- **Walk-forward**: Run walk-forward validation; keep **overfitting_score &lt; 1.5**. Tune thresholds on in-sample data, then validate on out-of-sample.
- **Regime robustness**: Where possible, run across different market regimes (e.g. high vs low volume) so Agent 4 can still meet the minimum trade count and is not disqualified for insufficient sample.
