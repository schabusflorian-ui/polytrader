# Decision Log: Rejected & Failed Approaches

When you try something and it doesn't work, add it here so the next agent doesn't repeat the mistake.

Format: What was tried, why it failed, what we did instead, date.

---

## Backlog — Deferred (Blocked on Data)

These are built but not wired in. Do not attempt to activate until the blockers are resolved.

- **BL-001** (2026-03): **Strategy concentration + CounterStrategy signals (Agent 22)**
  - `StrategyFingerprinter`, `StrategyConcentrationMonitor`, `CounterStrategy` all exist and are registered in TradePlanner.
  - **Why deferred**: `wallet_trades` has 336 rows across 326 traders — every wallet has 1–4 trades. `StrategyFingerprinter` requires ≥10 trades/wallet. Currently 0 wallets are classifiable; every market returns `concentration_data_unavailable`. `trader_market_activity` is 0 rows. `whale_position_snapshots` stale (single Feb-19 snapshot).
  - **What would unlock it**: (1) Wallet trade collection running continuously for 4–8 weeks; (2) At least hundreds of traders with ≥10 trades; (3) New `market_strategy_concentration` DB table + factor service integration (pre-compute, not inline — whale_follow_rate query is an inequality self-join that would cause sequential scans at scale); (4) Persist concentration snapshots to DB (current in-memory history is wiped on every restart, making NEW_STRATEGY_ENTERING alerts unreliable).
  - **What's live now**: CounterStrategy and WeatherForecastStrategy are registered in TradePlanner and auto_register. Migration 096 (`weather_ensemble_forecasts`) is applied. `WEATHER_FORECAST_ENABLED=true` by default.
  - **Strategy discovery gap**: StrategyFingerprinter classifies into 7 fixed archetypes. No unsupervised discovery infrastructure exists. UNKNOWN bucket captures everything that doesn't fit — but there's no follow-through on what UNKNOWN contains. Build clustering over fingerprint feature vectors (corr, both_sides_rate, whale_follow_rate, avg_interval, precision_rate) once data accumulates.

---

## Data Collection

- **DL-001** (2026-01, corrected 2026-03): Tried CLOB `/prices-history` with `interval=1h` — returned empty for all 272 markets tested. Root cause was two parameter bugs: (1) `interval` and `startTs`/`endTs` are mutually exclusive — sending both causes interval to silently override the time range; (2) `fidelity=1` over 24h trips a resolution limit. Additionally, resolved markets always return empty (by design). **For open markets: use `startTs`/`endTs` without `interval`, `fidelity=5`, `market=<token_id>` only. This now works and is our REST OHLCV path.** For resolved/historical markets: use Data API `/trades`.

- **DL-002** (2026-01): Tried CLOB `/markets` for market discovery. Returns only old markets (2021-2024), no current markets. **Use Gamma `/events?active=true&closed=false`** for active market discovery.

- **DL-003** (2026-02): Tried using `market.liquidity` for backtest market filtering/ranking. Failed because resolved markets have `liquidity=0` (it's a current API snapshot, not historical). **Use `volume_total` instead** — it's cumulative and survives resolution.

- **DL-004** (2026-02): Tried using `outcome.price` from database for backtest pricing. Failed because it's static (last-synced value, never updated). **Update from OHLCV bar close prices** during backtest data loading.

---

## Architecture

- **DL-010** (2025-01): Considered Apache Kafka for message queue between components. **Deferred** — overkill for current scale (single-instance deployment). Using direct calls between components. Revisit when horizontally scaling. See DECISION-005 in `ARCHITECTURE.md`.

- **DL-011** (2025-01): Considered Redis from day 1 for caching. **Deferred to Phase 3** — in-memory `TTLCache` is sufficient for single-instance. Now using Railway-managed Redis (`redis-q233.railway.internal`). See DECISION-004 in `ARCHITECTURE.md`.

- **DL-012** (2026-01): Considered JSON column for whale position snapshots (one row per whale, positions as JSON blob). **Chose normalized schema instead** — one row per position per snapshot. Better for filtering by market, outcome, tier. See DECISION-002b in `ARCHITECTURE.md`.

- **DL-013** (2026-02): Tried using `market.midpoint` attribute on market objects. **Does not exist** — this is a P0 bug in smart router. Use CLOB API `/midpoint` endpoint or calculate from orderbook.

---

## Operations

- **DL-020** (2026-02): Tried `LOG_LEVEL=INFO` on Railway. Hit 500 log/sec rate limit, causing log drops and missed diagnostics. **Default to `WARNING`**. Use `RAILWAY_LOG_LEVEL=INFO` only for short debugging sessions.

- **DL-021** (2026-02): Deployed custom Redis service on Railway. Switched to **Railway-managed Redis** (`Redis-Q233`). Use `REDISHOST=redis-q233.railway.internal`. The custom "redis" service was removed.

- **DL-022** (2026-02): Tried using `railway up --service <name>` to start services. **Not a valid Railway CLI command**. Use `railway service <name>` to switch context, then `railway scale 1` to start. Or use Railway Dashboard.

---

## Execution

- **DL-030** (2026-02): Execution service had fail-open validation — exceptions in the enhanced validator caused `approved=True` instead of rejecting the order. **Fixed to fail-closed** (`approved=False` on exception). See `docs/fixes/CRITICAL_BUGS_FIXED.md`.

- **DL-031** (2026-02): Execution service silently fell back to paper trading when it encountered errors in live mode. **Added `POLYTRADER_ALLOW_PAPER_FALLBACK=false`** to prevent silent mode switching in production. This is a data integrity issue, not a convenience feature.

- **DL-032** (2026-03): Exit orders used stale `position.current_price` (synced DB price) as the limit, causing 99.2% rejection rate — paper execution rejected when price gap exceeded 5%. **Fixed: fetch live orderbook bid and use `best_bid_price` as exit limit.** This is effectively a market sell (crossing the spread). **Future enhancement**: place limit at bid-ask midpoint with time-in-force (e.g., try midpoint for 5 min, then fall back to hitting the bid). Not needed for paper trading (measuring signal quality, not execution alpha) but important for live.

---

## Database

- **DL-040** (2026-02): Connection pool exhaustion caused by holding connections across long operations. **Set `pool_recycle=280`** (under Railway's 5-min proxy timeout). Also investigate `DB_POOL_RECYCLE_SECONDS` env var.

- **DL-041**: Tried running Alembic migrations on Railway. **We don't use Alembic** — migrations are plain SQL files in `migrations/` applied by `deployment/railway/run-migrations.py`. The bootstrap uses advisory lock ID `8675309`.

---

## Insider Detection / WebSocket Providers

- **DL-042** (2026-03): Tried Infura WebSocket for real-time insider detection. **Topic filtering broken** — sends ALL CTF Exchange events regardless of `topics` filter. Burned 52% of daily credit limit (1.57M of 3M) in 17 minutes. Same issue with Alchemy. Providers where filtering works: **Chainstack** (stable), **QuickNode** (stable), **dRPC** (unstable connections). All are expensive at ~7K events/min (~300M/month). **Switched to Goldsky subgraph polling** ($0/month, ~25 min latency).

- **DL-043** (2026-03): Insider detection polling mode returned zero results for weeks. Root cause: `lookback_minutes` defaulted to 5, but Goldsky subgraph has ~13-23 minute indexing delay. With `now() - 5min` as cutoff, the timestamp was always ahead of the subgraph's latest data. **Fixed by setting `lookback_minutes=30`**. Deduplication via `known_addresses` set prevents processing same address twice across overlapping windows.

- **DL-044** (2026-03): **Deferred backtest latency/edge-decay simulation (Agent 20).** Proposed: `latency_ms` fill delay, `ExecutionValidator` in backtest path, `EdgeDecayModel` integration — 11-step implementation. **Rejected**: all three features are no-ops on H1 bars (our only resolution). `latency_ms=500` on H1 bars: <0.02% of bar, always returns current price unchanged. `EdgeDecayModel` with 500ms elapsed: remaining edge ≈ 99.9%, nothing filtered. Short-lived-edge strategies (spread_capture, sum_of_prob_arb) already produce 0 trades on H1. **What was fixed instead**: (1) `simulate_fill()` timestamp bug — was using `datetime.now()` instead of backtest simulation time, causing `MarketImpactTracker` to see wall-clock time; (2) `BaseStrategy.min_timeframe` property + engine fidelity warnings for resolution-sensitive strategies. **Revisit when**: sub-5-minute OHLCV data becomes available. See G-062, G-063.

- **DL-045** (2026-03): **On-demand orderbook fetch at execution time rejected.** When trading loop creates orders for markets without orderbook data, we tried fetching from CLOB API on-demand in `trade_planner.py`. **Rejected because**: adds 200-500ms latency to execution hot path, duplicates orderbook ingestion without rate limiting/404 tracking/skip-lists, masks genuine no-liquidity signals (a market with no orderbook data is probably illiquid). **Fixed with**: pre-filter markets on orderbook availability BEFORE strategy evaluation (single batch SQL query via `OrderbookSnapshotRepository.get_latest_batch()`). Markets without fresh snapshots (>30 min) are skipped — no wasted compute, no doomed orders. See G-066.
