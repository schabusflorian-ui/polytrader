# Data Quality & Pipeline Template
> Validate data pipelines, diagnose data issues, and fix data quality problems.

## Pre-Load These Files

1. `docs/ref/GOTCHAS.md` -- read G-001 through G-014 (data + API traps)
2. `docs/ref/API_QUICK_REF.md` -- correct API endpoints and "Do NOT Use" section
3. `docs/ref/SERVICES.md` -- data-collection, orderbook-collection configs
4. `scripts/diagnostics/run_full_diagnostic.py` -- main diagnostic entry point
5. `scripts/diagnostics/validate_all_blockers.py` -- blocker validation script

## API Endpoint Quick Reference

| Use For | Endpoint | Auth |
|---------|----------|------|
| Historical data, OHLCV | Data API: `data-api.polymarket.com/trades` | No |
| Market discovery | Gamma: `gamma-api.polymarket.com/events?active=true&closed=false` | No |
| Orderbook, prices | CLOB: `clob.polymarket.com/book?token_id=` | No |
| Place orders | CLOB: `clob.polymarket.com/order` | **Yes** |

**DO NOT USE:** CLOB `/prices-history` (returns empty), CLOB `/markets` (returns old data only).

## Gotchas for This Task

- **G-001**: `market.liquidity` = current snapshot, not historical. Resolved markets = 0.
- **G-002**: Use `volume_total` for ranking -- cumulative, survives resolution.
- **G-003**: `outcome.price` in DB is static. Update from OHLCV bar close prices for backtesting.
- **G-010**: CLOB `/prices-history` returns EMPTY for ALL markets. Do NOT use.
- **G-011**: CLOB `/markets` returns only old markets (2021-2024). Use Gamma instead.
- **G-012**: Same slug, two IDs. Resolve via repository, never assume single ID.
- **G-013**: Rate limits -- Data API ~0.2s, Gamma 10/s, CLOB 15/s.
- **G-014**: Empty `clobTokenIds` = market not tradable. Always check.

## Decision Gates

| ASK before proceeding | EXECUTE autonomously |
|-----------------------|---------------------|
| Changing data ingestion frequency | Running diagnostics |
| Adding new data sources or APIs | Validating data freshness |
| Modifying database schema | Querying DB for quality metrics |
| Changing API endpoints in production code | Checking service logs |

## Workflow

1. **Run diagnostics**:
   ```
   python scripts/diagnostics/run_full_diagnostic.py
   ```
2. **Check data freshness**: query latest OHLCV bar timestamp in DB.
3. **Validate blockers**:
   ```
   python scripts/diagnostics/validate_all_blockers.py
   ```
4. **Check specific pipeline** if issue is isolated:
   - OHLCV: check `data-collection` service logs
   - Orderbook: check `orderbook-collection` service logs
   - Market discovery: verify Gamma API is responding
5. **If data missing**: check service status on Railway:
   ```
   railway logs --service data-collection --since 1h
   ```
6. **If API errors**: verify endpoint against `docs/ref/API_QUICK_REF.md` (not from memory).
7. **Fix** the identified issue.
8. **Re-run diagnostics** to confirm the fix.
9. **If Railway**: verify fix in Railway logs after deploy.

## Verification Checklist

- [ ] `run_full_diagnostic.py` passes all checks
- [ ] Latest OHLCV bar within expected recency (< 1 hour for active markets)
- [ ] No API calls to blacklisted endpoints (`/prices-history`, CLOB `/markets`)
- [ ] Rate limits respected (no 429 errors in logs)
- [ ] `validate_all_blockers.py` reports zero blockers
- [ ] Data pipeline producing expected output volume

## Anti-Patterns

- **DO NOT** use CLOB `/prices-history` for anything (G-010: returns empty)
- **DO NOT** use CLOB `/markets` for market discovery (G-011: returns old data)
- **DO NOT** assume `market.liquidity` is historical (G-001: current snapshot only)
- **DO NOT** hardcode API endpoints -- reference `docs/ref/API_QUICK_REF.md`
- **DO NOT** ignore rate limits -- cascading failures affect all services
