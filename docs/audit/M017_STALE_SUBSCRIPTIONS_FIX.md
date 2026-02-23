# M-017 Stale subscriptions (96%+) — Fix report

## Summary

- **Record_message wiring:** Verified. Subscription IDs at register and in `record_message` must match; callers pass `(market_id, clob_token_id)` and WebSocket payloads supply the same via `parse_price_message` (e.g. `token_id`). Comments added in `realtime_ingestion.py` at the register loop and at `sub_id`/`record_message` for both price and orderbook.
- **Configurable threshold:** Added `pipeline_stale_threshold_seconds` in `config.py` (default 60.0, env `PIPELINE_STALE_THRESHOLD_SECONDS`). Default `PipelineMonitor` in `RealtimeIngestionService` is created with `stale_threshold_seconds=get_settings().pipeline_stale_threshold_seconds`.
- **Tests:** Wiring tests in `tests/unit/test_pipeline_monitor.py`: same ID at register and record_message keeps subscriptions fresh; different ID in record_message creates a separate (auto-registered) subscription and the originally registered one stays stale when made old. Config/threshold tests: `PipelineMonitor(stale_threshold_seconds=120)` sets `heartbeat.stale_threshold == 120`; `RealtimeIngestionService(monitor=None)` uses settings when creating the default monitor (patch `get_settings`). Suite run: `pytest tests/unit/test_pipeline_monitor.py -v` — all passed. Prescribed broader suite includes known failing tests (data_quality_fixes, integration ARRAY/SQLite); M-017-specific tests pass.
- **Reconnect:** WebSocket client re-subscribes using the same stored subscription messages; `RealtimeIngestionService` does not re-register on reconnect (only in `start(market_outcomes)`). No different ID scheme after reconnect; no change needed.

## Root cause: orderbook outcome_id mismatch (fixed)

- **Price path:** Already used `parse_price_message(data)`, which normalizes `outcome_id = data.get("asset") or data.get("asset_id") or data.get("token_id")`, so price subscription IDs could match register.
- **Orderbook path:** `_handle_orderbook_update` used only `data.get("asset")` for outcome_id. If Polymarket sends orderbook updates with `asset_id` or `token_id` but not `asset`, we got `outcome_id is None`, skipped `record_message`, and every orderbook subscription stayed stale — a direct cause of 96%+ stale when roughly half of registered subs are orderbook.
- **Fix:** Added `parse_orderbook_message(data)` in `price_message_parsing.py` with the same fallbacks as price (`asset` \| `asset_id` \| `token_id`; `market` \| `condition_id`). Orderbook handler now uses it so subscription IDs at record_message match the format used at register (CLOB token_id).

## Production validation (confirm ID mismatch / effectiveness)

1. **Diagnostic logging added**
   - **`subscription_ids_registered`** (DEBUG): At `start()`, logs a sample of registered subscription IDs (price and orderbook). Compare with IDs seen in messages.
   - **`subscription_heartbeat_skipped`** (DEBUG): When orderbook handler skips due to missing `market_id` or `outcome_id`, logs `stream=orderbook`, `data_keys=...`. If this appears often, payloads use different keys than we read.
   - **`heartbeat_auto_registered`** (DEBUG): When a message arrives for a subscription_id that was never registered, HeartbeatMonitor auto-registers and logs this. Many such logs indicate IDs at message time differ from IDs at register (mismatch).

2. **How to confirm in production**
   - Set log level to DEBUG for `polytrader.data.ingestion` (or the relevant loggers). Deploy and run for a short window.
   - **If `subscription_heartbeat_skipped` (orderbook) appears frequently** → payloads were using keys we didn’t read; the new `parse_orderbook_message` fix should stop this and reduce stale %.
   - **If `heartbeat_auto_registered` appears often** → messages use a different ID format than register (e.g. DB outcome id vs clob_token_id); compare `subscription_ids_registered` sample with the IDs in `heartbeat_auto_registered` to identify the pattern.
   - **After deploy:** Check `subscription_health_check` logs; if `stale_percentage` drops after the orderbook parser change, the root cause was orderbook outcome_id extraction. If it remains high, use the logs above to decide if a normalizer (e.g. outcome_id → clob_token_id) is needed.

## Files changed

- `src/polytrader/core/config.py` — added `pipeline_stale_threshold_seconds`
- `src/polytrader/core/price_message_parsing.py` — added `parse_orderbook_message` (same outcome_id fallbacks as price)
- `src/polytrader/data/ingestion/realtime_ingestion.py` — import `get_settings`, default monitor uses settings; comments at register and record_message; orderbook uses `parse_orderbook_message`; DEBUG logs `subscription_ids_registered`, `subscription_heartbeat_skipped`
- `src/polytrader/data/ingestion/pipeline_monitor.py` — DEBUG log `heartbeat_auto_registered` when a message arrives for an unregistered sub_id
- `tests/unit/test_pipeline_monitor.py` — wiring tests (`TestSubscriptionIdWiring`), config/threshold tests
- `tests/unit/test_ohlcv_collection_parsing.py` — tests for `parse_orderbook_message` (asset, asset_id, token_id, condition_id, empty)

## Sign-off

Do not merge to main until sponsor sign-off (per AGENT_AUDIT_CONTRIBUTION.md §3).
