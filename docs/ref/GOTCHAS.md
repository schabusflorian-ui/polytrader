# Gotchas & Traps

Things that have bitten agents before. Read the relevant section before working in that area.

---

## Data & Backtesting

- **G-001**: `market.liquidity` is a CURRENT snapshot, not historical. Resolved markets have `liquidity=0`. Never use for backtest ranking/filtering.
- **G-002**: Use `volume_total` for ranking/filtering in backtests. It's cumulative and survives market resolution.
- **G-003**: `outcome.price` in DB is static (last-synced value). For backtesting, update from OHLCV bar close prices. See `data_provider.py:get_prefetched_market_state()`.
- **G-004**: `bar_ts_index = {}` (empty dict) causes the backtest engine to fall back to processing ALL markets at every timestamp. Always verify the index is populated.
- **G-005**: Prefetched outcomes are SHARED instances across timesteps. Mutation is OK for price updates — this is by design.
- **G-006**: Binary markets have BOTH YES and NO tokens stored in `outcomes` table. Their prices are complementary (YES + NO ≈ 1.0). OHLCV bars are stored per `outcome_id`, so a market can have bars for both tokens. Any query aggregating OHLCV across a market MUST filter to one outcome_id — otherwise you get alternating YES/NO prices that look like wild 80%+ swings but are actually data corruption. Fixed in `get_recent_prices_for_markets()` and `stream_prices_for_markets()` via `func.min(outcome_id)` subquery.
- **G-007**: Backfill trade filtering must match by `asset` (token_id) only, NOT by `conditionId` OR `asset`. The `conditionId` is shared across YES and NO tokens, so matching on it includes BOTH sides' trades, producing OHLCV bars with mixed YES/NO prices. Fixed in `backfill.py` line ~961.

---

## External APIs

- **G-010**: CLOB `/prices-history` — **resolved markets always return empty** (confirmed GitHub Issue #189). Works for open/active markets IF called correctly: use `startTs`/`endTs` WITHOUT `interval` (they are mutually exclusive — sending both causes interval to silently override the time range), `fidelity=5` or higher (fidelity=1 over 24h trips a resolution limit returning empty), and only the `market` param (not `tokenID`). We use this endpoint for REST OHLCV collection of TMA markets.
- **G-011**: CLOB `/markets` returns only old markets (2021-2024). Do NOT use for market discovery. Use Gamma `/events?active=true&closed=false` instead.
- **G-012**: Same market slug can appear with two different numeric IDs (`event_id` vs `id`). The repository handles this via `market_aliases`. Always resolve markets via the repository, never assume a single ID. See DECISION-006 in `ARCHITECTURE.md`.
- **G-013**: Rate limits — Data API: ~0.2s between requests. Gamma: 10 req/s burst 20. CLOB: 15 req/s burst 30.
- **G-014**: Some Gamma markets have empty `clobTokenIds` — these markets are not tradable yet. Always check before processing.

---

## Railway & Deployment

- **G-020**: `LOG_LEVEL` defaults to `WARNING` on Railway (500 log/sec rate limit). Use `RAILWAY_LOG_LEVEL=INFO` only for short debugging sessions, then set it back.
- **G-021**: Railway storage is **ephemeral**. Never persist state to local filesystem. Use PostgreSQL or Redis.
- **G-022**: Push to `main` = auto-deploy for services with `watchPatterns`. The `backtest` service has NO watchPatterns (won't auto-deploy).
- **G-023**: Service names differ between `railway.toml` and Railway dashboard. The trading worker is `paper-trading` in `railway.toml` but `"trading loop"` (with space) in Railway CLI. Use `railway service "trading loop"` to link. Other mistakes: "analytics" (no such service), "whales" (correct: `polytrader-whales`), "intelligence" (correct: `polytrader-intelligence`).
- **G-024**: Only `api` and `data-collection` have HTTP health checks. All other services are workers with NO HTTP endpoints. Don't try to curl them.
- **G-025**: Railway DB proxy timeout is 5 minutes. Pool recycle is set to 280s to stay under this. If you see `Connection reset`, this is likely the cause.
- **G-026**: Railway restart policy is `ON_FAILURE` with max 3 retries. After 3 crashes, the service stays down and requires manual intervention (redeploy or scale).

---

## Code Patterns

- **G-030**: 17+ P0 async/sync mixing bugs documented in `.cursor/audit/020_async_sync_mixing_findings.md`. Multiple files use `async with self.database.session()` on a sync context manager. Check audit before touching async code.
- **G-031**: `POLYTRADER_ALLOW_PAPER_FALLBACK=false` in production. The execution service had a bug where exceptions caused silent fallback to paper trading — this is a data integrity risk. See `.cursor/audit/001_execution_service_findings.md`.
- **G-032**: Kill switch fail-safe: if DB is unreachable, `is_active()` returns `TRUE` (halt trading). This is correct behavior — DB outage = automatic trading halt.
- **G-033**: `database.get_session()` does not exist but is called in multiple files. Use the correct session pattern from `core/database.py`. See audit finding 021.

---

## Factors & Analytics

- **G-044**: Whale/smart money factors work correctly but return defaults for most markets. Only 11 tracked whales populate `trader_market_activity` (8,881 records via `whale_trade_deriver.sync_to_trader_market_activity()`). `smart_money_factor` returns 0.2 (default) and `whale_activity_factor` returns 0.0 for markets without whale activity. To increase coverage: add whale addresses to `curated_whales.py` or expand leaderboard discovery.
- **G-045**: Factor coverage health check denominator must use recently-calculated markets (4-hour window), NOT all open markets (~112K). Tier 2 incremental updates only recalculate ~8K markets with new data. Using all open markets as denominator guarantees a false-positive `low_factor_coverage` ERROR.
- **G-046**: `StrategyContext.max_factor_age_minutes` must be >= Tier 2 interval (60 min) + buffer. If set too low (e.g. 30 min), signal engine nullifies factors for non-Tier-1 markets during the gap between Tier 2 runs. Config value is 75 min (in `config.py`); ensure it propagates to StrategyContext construction in `trade_planner.py`.
- **G-069**: **Tier 2 enhanced factor coverage (sentiment_divergence 12%, crowding 25%, sm_momentum 21%) is NOT a bug.** These factors require whale positions joined through `trader_market_activity` (TMA), which only has rows for markets where tracked whales actually traded. 42K markets have whale snapshots but only ~88/500 survive the full JOIN chain (`trader_profiles` + TMA). Whales concentrate in high-liquidity Tier 1 markets. The factors correctly return None for markets with no whale activity; composite score falls back to core factors (momentum, volatility, liquidity) which have ~100% coverage. Coverage will grow naturally as whale monitoring accumulates more TMA data.

---

## Research Pipeline

- **G-040**: `BacktestConfig.min_confidence` default is `0.5`, but `research_runner` overrides it to `0.05`. If you're running backtests outside the research runner, set this explicitly or you'll filter out most signals.
- **G-041**: Walk-forward split: 60% train, 5% purge, 15% validation, 20% OOS. The purge gap prevents information leakage between train and validation.
- **G-042**: Set `RESEARCH_RUN_ID` env var to bypass checkpoint and force a fresh research run.
- **G-043**: `SignalFunnelTracer` fields for debugging signal flow: `raw_signals_generated`, `signals_after_aggregation`, `orders_created`, `fills_executed`.
- **G-047**: `SignalEngine._should_skip_market()` guards (resolved, extreme prices, zero liquidity, stale OHLCV) use CURRENT DB state, not point-in-time. In backtest mode these guards must be bypassed via `reference_time` parameter — otherwise all historical markets are skipped as `market_resolved` or `ohlcv_stale`. Fixed in `signal_engine.py`: when `reference_time` is set (backtest), all guards are skipped.
- **G-048**: `EdgeCalculator` expects `min_edge_threshold` in percent form (5.0 = 5%), but config files, strategies, and PARAMETER_SPACES all use decimal form (0.05 = 5%). Auto-normalization added: values < 1.0 are multiplied by 100. The `integrated_strategy_evaluator` had its own workaround (`raw * 100 if raw < 1.0`); now EdgeCalculator handles it natively.
- **G-049**: `FeatureExtractor._extract_time_features()` used `datetime.now(UTC)` instead of a backtest reference time. In backtesting, all resolved markets get negative `time_to_close_hours`, which triggers time-to-close penalties and kills confidence below threshold → 0 trades. Fix: added `reference_time` parameter to `extract()`, strategies pass `context.current_time`. Defense-in-depth: confidence penalty guarded against `time_to_close_hours <= 0`. CLI script also creates naive datetimes — auto-normalized to UTC in `_extract_time_features`.

---

## Insider Detection

- **G-050**: Goldsky orderbook-subgraph has a **40-65+ minute indexing delay** behind real-time (measured 2026-03-04, variable). The `lookback_minutes` parameter must be >= 90 to reliably capture events. Default was increased from 30→90 after discovering delays much larger than original ~23 min estimates. Check via env var `TRADER_DETECTION_LOOKBACK_MINUTES` on Railway.
- **G-051**: Infura and Alchemy WebSocket `eth_subscribe` topic filtering is **broken at the provider level**. Both send ALL contract events regardless of the `topics` filter. The filtering code is correct (verified against Polygon bor source). Chainstack, QuickNode, and dRPC filter correctly.
- **G-052**: The CTF Exchange contract address (`0x4bFb41d5...`) appears as maker/taker in subgraph events, creating false positive "fresh wallet" alerts. Not currently filtered — downstream signal converter handles this.
- **G-053**: Subgraph `makerAmountFilled` / `takerAmountFilled` are in **wei** (6 decimals for USDC). Divide by 1,000,000 to get USD. ~95% of trades are < $100; only ~0.8% are >= $500.
- **G-054**: Subgraph returns **token_ids** (outcome.id, 75-78 chars) not **condition_ids** (markets.id, 7 chars). `FreshWalletSignalConverter` resolves via `outcomes` table join. Without resolution, InsiderSignalStrategy and SignalCollector lookups by `market.id` find zero matches.

- **G-056**: Long-lived `async with database.async_session() as session:` (held for entire service lifetime) gets **permanently poisoned** when Railway's DB proxy kills the idle connection after ~5 min. First error: `InterfaceError: cannot call PreparedStatement.fetch(): underlying connection is closed`. Then every subsequent query fails with `Can't reconnect until invalid transaction is rolled back`. Fix: use **session-per-operation** (`async with self._database.async_session() as session:` inside each method) for worker services.
- **G-057**: DB backup restores can **drop columns** added by recent migrations. The `trade_side` column on `fresh_wallet_alerts` was lost after a restore, silently failing every `_save_alert()`. Always re-run `run-migrations.py` after restores, or use `IF NOT EXISTS` in ALTER TABLE statements.
- **G-058**: Critical error logs at **DEBUG level** are invisible on Railway (default `WARNING`). The detector had `_generate_alert_failed`, `save_wallet_trade_failed`, and `database_fetch_failed` all at DEBUG — failures went unnoticed for 2 weeks. Always use WARNING or higher for unexpected failures.

## Backtesting

- **G-055**: `max_markets` parameter critically affects backtest results. With `max_markets=100`, only ~99 markets load and produce 0 trades. With `max_markets=200`, ~193 markets load and produce 33+ trades. Signal-producing markets concentrate in the 100-200 range. **Always use `--max-markets 200` (or higher) for meaningful backtests.** The optimization pipeline should default to 200.
- **G-059**: `market.volume_24h` is a CURRENT snapshot (same as `liquidity` — see G-001). Resolved markets have `volume_24h=0`. Strategies that check `liquidity < min OR volume_24h < min` reject ALL resolved markets (e.g., 7 tail risk variants, producing 0 trades). Fix: backtest engine overrides `volume_24h` from OHLCV rolling 24h volume, same pattern as the liquidity proxy.
- **G-060**: Strategies using `datetime.now(timezone.utc)` for time-to-close calculations are WRONG during backtesting. In a 2024 backtest running in 2026, `datetime.now()` returns 2026 — making all time deltas ~14 months off. Use `context.current_time or datetime.now(timezone.utc)` (from `StrategyContext`) or `market_data.timestamp`. This does NOT affect paper/live trading where wall-clock time is correct. Fixed in: tail_risk_variants.py, time_decay_mixin.py, market_efficiency_strategy.py, optimal_timing_strategy.py, temporal_pattern_strategy.py.
- **G-061**: The `StrategyOptimizationPipeline` overfitting score is `train_sharpe / test_sharpe`. This breaks completely when BOTH values are negative (common with low-frequency strategies in short windows): a large negative / small negative = large positive score that looks like extreme overfitting but is meaningless. The score is only valid when at least one window has positive Sharpe. Also: walk-forward train windows < 20 days produce too few trades (often 3-5) for reliable Sharpe estimates — don't trust train-side metrics when `train_trades < 10`. Focus on holdout Sharpe and raw OOS trade count instead.
- **G-062**: `latency_ms` in `Simulator.__init__()` is dead code — stored but never read by `simulate_fill()`. This is intentional: on H1 bars (our standard resolution), 500ms latency is <0.02% of bar duration and has no impact. Latency-adjusted fills only matter at ≤5-minute bar resolution, which we don't currently use. Do NOT build latency simulation infrastructure until sub-5-minute OHLCV data is available. The `simulate_fill()` timestamp bug (using `datetime.now()` instead of backtest time) was fixed separately. See DL-044.
- **G-063**: Strategies with microstructure or spread-capture edges produce meaningless backtest results on H1 bars. The `BaseStrategy.min_timeframe` property flags strategies that need finer-grained data. The backtest engine emits `strategy_fidelity_mismatch` warnings when timeframe is too coarse. Check logs for these warnings before trusting results from `predictive_orderflow`, `spread_capture_strategy`, or `statistical_arbitrage` (microstructure component).

## Paper Trading

- **G-064**: Safety limits using mark-to-market exposure (`current_price * quantity`) create a **martingale trap**. When a position loses value, its exposure shrinks, freeing capacity to buy MORE of the same loser. Example: buy at $0.50 → hits 15% limit; price drops to $0.10 → only 3% exposure → buy 5x more → price drops again → repeat. Fix: use **cost-basis** (`entry_price * abs(quantity)`) for position limit checks. See `trade_planner.py` `positions_for_safety` construction.
- **G-065**: After paper trading bankruptcy reset, there is **no cooldown** — trading resumes within seconds. `drawdown_protection.reset()` clears `_cooldown_end_time`, and `_positions_closed = False` allows immediate re-entry. Multiple `DrawdownProtection` instances (max_drawdown_protector vs risk_manager) don't share state in real-time. Fix: store cooldown timestamp in `system_state` DB table (key `bankruptcy_cooldown_until`), enforce in `paper_execution.py` which is the single gateway for all paper orders.
- **G-066**: **Market universe divergence causes 96.8% order rejection.** orderbook-collection selects top 200 markets by `volume_24h DESC`; trading loop selects ~155 via factor analysis + insider signals + stat arb + rotation. Markets found by the trading loop but outside the top-200 lack orderbook snapshots → `paper_execution.py` Gate 4 rejects with "No orderbook or price data". Fix: pre-filter markets on orderbook availability in `trade_planner.py` (batch check via `OrderbookSnapshotRepository.get_latest_batch()`) before strategy evaluation. See DL-045.
- **G-067**: **Factor batch whale queries use numeric `markets.id` but `whale_position_snapshots.market_id` stores hex CTF condition_ids** (same class as G-054). Pre-screening and batch data loading found zero whale data for any market, causing `sentiment_divergence_factor`, `crowding_risk_factor`, and `smart_money_momentum_factor` to be permanently NULL. Fix: JOIN via `markets.condition_id` to bridge numeric→hex in `factor_calculation_service.py` pre-screening and batch queries.
- **G-069**: **CLOB `/book` API returns bids ascending (worst→best) and asks descending (worst→best).** Taking `bids[0]`/`asks[0]` gives the WORST prices (e.g., bid=0.01, ask=0.99) instead of the BEST prices. This caused 196% spread calculations on markets that actually had 1-5% spreads, rejecting all whale/insider signals as `spread_too_wide`. Fix: sort bids descending and asks ascending before extracting best prices. All four orderbook parsers affected: `CLOBClient._parse_orderbook`, `RTDSClient._parse_orderbook`, `OrderbookIngestionService._parse_ws_orderbook_event`, `OrderbookStreamingService._parse_orderbook_data`.
- **G-068**: **Local `.env` `DATABASE_URL` points to `localhost:5432` (dev DB), NOT Railway production.** Railway services use `postgres.railway.internal:5432` (private network). To query production data: use the API (`/api/analytics/factors/market/{id}`), or get the public proxy URL via `railway variables --service api --json` and replace `postgres.railway.internal:5432` with `metro.proxy.rlwy.net:54289`. Local dev DB has stale/empty tables (e.g., 219 whale snapshots vs 8.9M in prod, 40 trader profiles vs 26K). Never trust local DB counts for production verification.
