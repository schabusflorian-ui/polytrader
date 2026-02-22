# F4 — Orderbook Data: Are We Getting the Right Data?

**Role:** Orderbook data quality and consumer audit  
**Date:** 2026-02-22  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §4b F4  
**Context:** CLAUDE.md, ARCHITECTURE.md, Railway API/Redis/Postgres as in audit plan.

**Audit contribution:** Per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2 — report in `docs/audit/` under this filename; no other agent’s report edited. Proposed issues merged into [MASTER_ISSUE_LIST.md](MASTER_ISSUE_LIST.md) (M-039 done, M-044–M-046 open). Fix M-039 implemented; await sponsor sign-off before merge to `main`.

---

## 1. Data flow: collection → storage → consumers

### 1.1 Collection

| Component | Location | Railway config |
|-----------|----------|----------------|
| **Entry** | `scripts/core/start/start_orderbook_collection.py` | `startCommand`: `python scripts/core/start/start_orderbook_collection.py --mode snapshot --interval 60 --limit 200` |
| **Snapshot ingestion** | `OrderbookIngestionService` in `data/ingestion/orderbook_ingestion.py` | Uses CLOB client `get_orderbook(market_id, outcome_id)` (sync); resolves outcome_id via DB (outcomes.id ↔ CLOB token). |
| **Streaming** | `OrderbookStreamingService` in `data/ingestion/orderbook_streaming.py` | Not used on Railway (snapshot-only). WebSocket → parse → handlers; can persist via handler. |
| **Intelligence path** | `data/intelligence/collector.py` → `_collect_orderbook(market_id)` | Writes to `OrderbookSnapshotRepository`; used when mode=full (not default on Railway). |

**Railway orderbook-collection service:** 384MB RAM, 0.5 vCPU; snapshot every **60s**, **200 markets** (default script is 300s/100 in docs; Railway overrides to 60/200).

**Data source:** Polymarket CLOB API only (REST). No Goldsky/subgraph for orderbook; subgraph is for trades/orders history.

### 1.2 Storage

| Item | Detail |
|------|--------|
| **Table** | `orderbook_snapshots` (migration 001) |
| **Key columns** | `id`, `market_id`, `outcome_id`, `timestamp`, `best_bid_price`, `best_bid_size`, `best_ask_price`, `best_ask_size`, `midpoint`, `spread`, `bids` (JSONB), `asks` (JSONB), `created_at` |
| **Indexes** | `idx_orderbook_snapshots_market_outcome_timestamp`, `idx_orderbook_snapshots_outcome_id` (003/010/063 as applicable) |
| **Repository** | `OrderbookSnapshotRepository` in `data/storage/repositories/market_repository.py`: `create`, `get_latest(market_id, outcome_id)`, `get_recent(market_id, outcome_id, limit, since)`, `get_latest_multi(market_ids)`, bulk create. |
| **Retention** | Migration 014: 1 year for `orderbook_snapshots` **only when TimescaleDB is present**. Railway Postgres does not use TimescaleDB, so **retention is not active** on Railway; table can grow unbounded. |

**What we store:** Full depth (bids/asks JSONB), best bid/ask, midpoint, spread, per (market_id, outcome_id, timestamp). Granularity = one row per snapshot per outcome; frequency = collection interval (60s on Railway).

### 1.3 Consumers

| Consumer | Use | Data needs |
|----------|-----|------------|
| **OrderbookAnalyzer** | Spread/depth/imbalance, flow, informed trading, liquidity events, flow toxicity, hidden orders, slippage | Latest snapshot or history from DB; optional streaming; trade stream for flow (in-memory from streaming). |
| **Signal engine** | `MarketData.orderbook`, `orderbook_by_outcome`, `orderbook_history` (last N snapshots) | `get_recent` for primary outcome + history; optional all-outcomes. |
| **Trade planner** | Edge/execution validation, orderbook signals (15% weight), execution fill simulation | `get_latest` for execution; `analyze_order_book` for signals. |
| **OrderbookAwareSizer / LiquidityAnalyzer** | Optimal entry, split/size, slippage, depth utilization | Single snapshot (latest) per market/outcome. |
| **API** | `/orderbook/analysis/{market_id}`, `/orderbook/markets/active` | Latest snapshot; list markets with recent data. |
| **Strategies** | Orderflow, microstructure, statistical arb, sentiment confirmation, predictive orderflow, market efficiency | Snapshot or history; many support OHLCV proxy when orderbook missing. |
| **ML OrderbookFeatures** | Feature extraction for Agent 01 | **Broken:** calls `analyzer.get_snapshot(outcome_id)` which does not exist (OrderbookAnalyzer has `_get_latest_snapshot(market_id, outcome_id)`). |

---

## 2. Gap analysis

### 2.1 Are we storing the right data?

- **Fields:** Yes. We have best bid/ask, full bids/asks JSONB, midpoint, spread, and repository exposes derived fields (bid_depth, ask_depth, total_depth, imbalance_ratio) on the model. Sufficient for spread, depth, imbalance, slippage, and liquidity events.
- **Granularity:** Per-outcome, per-snapshot. Matches strategy and execution needs.
- **Frequency:** 60s on Railway. Guide recommends 300s to match OHLCV; 60s is finer and acceptable for microstructure, but increases row count and API load.

### 2.2 Coverage and freshness

- **Markets covered:** Railway limit 200; discovery is “open markets” by liquidity (market_repo.list_open), then filtered to current (end_date ≥ 2024 or null) and outcomes with CLOB token IDs. Only a subset of attempted markets return non-404 orderbooks (see Phase 2 doc: ~10% success is expected).
- **Gaps:**
  - **Market set:** 200 may miss active markets not in top by list_open; no explicit “orderbook-available” pre-filter, so many 404s.
  - **Outcomes:** Each market can have multiple outcomes; we collect per outcome (correct), but 200 “markets” can mean 200–400+ outcome-level snapshots per cycle.
  - **Freshness:** 60s interval is good for execution (trade planner uses 180s max orderbook age). Signal engine and strategies use “latest” or recent history; if collection lags or fails, they get stale or None and fall back to proxy/empty.

### 2.3 What strategies and execution need vs what exists

| Need | Status |
|------|--------|
| Latest snapshot for execution/sizing | ✅ `get_latest`; orderbook-collection at 60s. |
| History for spread percentile, liquidity events | ✅ `get_recent(..., limit, since)`; need enough snapshots (e.g. 24h for spread percentile). |
| Trade stream for flow/VPIN/toxicity | ⚠️ Only if streaming is used; snapshot-only collection does not populate trade stream; flow/toxicity rely on in-memory `recent_trades` from streaming, so **under snapshot-only they are weak or neutral**. |
| Multi-outcome orderbooks for signal engine | ✅ Optional load for all outcomes. |
| Backtest point-in-time snapshot | ✅ Strategies use `snapshot_override` to avoid look-ahead. |

### 2.4 Snapshot vs streaming

- **Current choice (Railway):** Snapshot only (60s). Fits reliability and simplicity; avoids WebSocket stability and rate limits.
- **Trade-off:** Flow-based metrics (buy/sell pressure, net flow, flow momentum, whale direction, flow toxicity, hidden orders) depend on **trade execution stream**. With snapshot-only, those metrics fall back to neutral or limited data; streaming would be needed for full flow/toxicity quality.
- **Conclusion:** Snapshot is correct for “right data” for spread, depth, slippage, and liquidity events. For flow and toxicity, snapshot is insufficient; either accept degraded flow signals or add streaming (or a separate trade-feed) for orderbook-collection or paper-trading.

### 2.5 Specific issues

1. **API route bug — wrong column:** In `api/routes/orderbook.py`, `get_markets_with_orderbook_data` filters by `OrderbookSnapshotModel.snapshot_time`. The schema and model use **`timestamp`**, not `snapshot_time`. This will cause runtime error or empty results. **Fix:** Use `OrderbookSnapshotModel.timestamp`.
2. **ML OrderbookFeatures:** Calls `self.analyzer.get_snapshot(outcome_id)`. `OrderbookAnalyzer` has no public `get_snapshot`; it has `_get_latest_snapshot(market_id, outcome_id)`. So ML feature extraction is broken (wrong method and missing market_id). **Fix:** Add a public method that takes (market_id, outcome_id) and returns latest snapshot, or pass market_id into OrderbookFeatures.extract and call _get_latest_snapshot (or a new get_snapshot(market_id, outcome_id)).
3. **Doc vs Railway:** ORDERBOOK_COLLECTION_GUIDE refers to `scripts/start_orderbook_collection.py`; actual entry is `scripts/core/start/start_orderbook_collection.py`. Guide says “0 snapshots” and 5min/100; Railway runs 60s/200. Update guide to match production path and note Railway overrides.

---

## 3. Recommendations

### 3.1 Schema and retention

- **Retention:** On Railway, TimescaleDB retention is not active. Either:
  - Add application-level retention (e.g. delete or archive `orderbook_snapshots` older than 1 year), or
  - Document that retention is not applied and monitor table size; plan migration 014 or app-level cleanup when approaching 1M+ rows.
- **Schema:** No change required for current consumers; indexes (market_id, outcome_id, timestamp) are in place.

### 3.2 Collection settings

- **Interval:** 60s is acceptable; if API or DB load is high, consider 120s to align with “fresh enough” for 180s max orderbook age.
- **Limit:** 200 is reasonable; Phase 2 analysis suggests focusing on “orderbook-available” markets rather than blindly increasing limit. Consider filtering to markets that have previously returned orderbook data (if tracked) or to a curated set.
- **Modes:** Keep snapshot as default on Railway. Document that streaming is for flow/toxicity and not currently used in production.

### 3.3 Consumers and correctness

- **Fix API:** Use `OrderbookSnapshotModel.timestamp` in `/orderbook/markets/active`.
- **Fix ML OrderbookFeatures:** Resolve `get_snapshot` — e.g. add `get_snapshot(market_id, outcome_id)` on OrderbookAnalyzer and have OrderbookFeatures.extract take market_id and outcome_id and call it.
- **Document flow/toxicity limitation:** With snapshot-only, flow and toxicity signals are limited; strategies that rely on them should be aware or use OHLCV proxy where applicable.

### 3.4 Observability

- **Health:** orderbook-collection has no HTTP healthcheck (railway.toml). Consider a simple metric (e.g. “last successful snapshot time” or “snapshots in last 5 min”) exposed via a small sidecar or shared health endpoint if needed for alerting.
- **Logging:** Ingestion already logs `orderbook_snapshot_ingested` / `orderbook_ingestion_failed`; ensure one log per cycle or per batch is enough to detect stalls without flooding.

---

## 4. Summary

- **Data flow:** Collection (snapshot 60s, 200 markets) → CLOB API → OrderbookIngestionService → `orderbook_snapshots` → repositories → signal engine, trade planner, Kelly sizer, API, strategies.
- **Right data:** Stored fields and granularity are correct for spread, depth, slippage, and liquidity events. Flow/toxicity need trade stream (streaming or other feed) to be fully effective; snapshot-only is a known limitation.
- **Gaps:** (1) API uses non-existent `snapshot_time` column → fix to `timestamp`. (2) ML OrderbookFeatures calls non-existent `get_snapshot(outcome_id)` → add/get correct API and pass market_id. (3) Retention not active on Railway → app-level retention or document and monitor. (4) Doc vs production path/params → align guide with `scripts/core/start/` and Railway 60s/200.
- **Snapshot vs streaming:** Snapshot is the right default for production; streaming is optional for richer flow/toxicity and is not required for “right data” for core microstructure (spread, depth, execution sizing).
