# Agent 07: Market Efficiency — Validation and Testing

How to run tests and validation for Agent 07 (Market Efficiency Scoring) strategies and implementation.

## Unit tests

Run all Agent 07 unit tests (efficiency scorer, anti-arbitrage filter, regime monitor):

```bash
pytest tests/unit/signals/test_market_efficiency_scorer.py \
       tests/unit/signals/test_anti_arbitrage_filter.py \
       tests/unit/observability/test_market_regime_monitor.py -v
```

These tests cover:

- Efficiency score validity (0–1), regime enum, priority (0–1)
- Tight vs wide spread → higher vs lower efficiency
- Regime classification (BOT_DOMINATED, EFFICIENT, SEMI_EFFICIENT, INEFFICIENT)
- `should_skip_market` and `is_arbitrage_dominated` (2+ red flags → skip)
- Arbitrage persistence (short history, tight arbitrage)
- MarketRegimeMonitor: `log_market_regimes`, `detect_regime_changes`
- OHLCV input to scorer

## Integration tests

Integration tests use a test database (sqlite by default). They require `aiosqlite`; if it is not installed, the integration tests are skipped.

```bash
pytest tests/integration/test_agent07_market_efficiency.py -m integration -v
```

Set `TEST_DATABASE_URL` if you want a different DB (e.g. `sqlite:///./test_agent07.db`).

Integration tests cover:

- `MarketFilter.filter_markets` with `max_efficiency_score`, `filter_arbitrage_markets`
- Filter by `allowed_regimes` (e.g. INEFFICIENT, SEMI_EFFICIENT)
- Anti-arbitrage filter excluding markets with 2+ red flags
- Efficiency scorer + MarketRegimeMonitor regime distribution
- Priority scoring ordering

## Validation script

The validation script runs the efficiency scorer, anti-arbitrage filter, and regime monitor on a set of markets and prints regime distribution and filtering stats.

**Dry run (mock markets, no database):**

```bash
python scripts/validation/validate_agent07_efficiency.py --sample 0
```

**With database (load open markets):**

```bash
python scripts/validation/validate_agent07_efficiency.py --max-markets 50
```

**Limit markets and run filter:**

```bash
python scripts/validation/validate_agent07_efficiency.py --max-markets 20 --run-filter
```

**Options:**

- `--max-markets N` — Max markets to load and score (default 50)
- `--sample 0` — Use 5 mock markets only (no DB)
- `--run-filter` — Call `MarketFilter.filter_markets(max_efficiency_score=0.7, filter_arbitrage_markets=True)` and print count

### Manual validation (from AGENT_07_MARKET_EFFICIENCY.md)

1. **Bot detection on known bot-dominated markets**  
   Run the validation script with DB; inspect markets with high volume (e.g. > $500k), crypto, or tight spreads. Expect higher `bot_activity_score` and BOT_DOMINATED / EFFICIENT regimes when orderbook/data indicate bots.

2. **Backtest: avoid unprofitable markets**  
   In backtests, enable efficiency filtering (`max_efficiency_score=0.7`, `filter_arbitrage_markets=True`) and confirm that excluding efficient/bot-dominated markets improves or does not harm performance.

3. **Live: filtered markets more profitable**  
   In live or paper runs, compare PnL or hit rate on markets that pass the efficiency filter vs those that do not; filtered set should be more profitable on average.

## Success metrics (from prompt)

- **Avoidance**: Filter out 30–40% of markets (efficiency traps)
- **Targeting**: Concentrate 70% of capital in top 20% markets by priority
- **Performance**: Strategies perform 20%+ better on INEFFICIENT vs EFFICIENT markets
- **Bot detection**: 90%+ accuracy on known bot-dominated markets

Use the validation script and integration tests regularly to check regime distribution and that filtering behaves as expected.
