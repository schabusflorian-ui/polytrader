# F1 — Insiders: 3rd Party Services Audit

**Audit:** Railway 3rd Party Audit (Focused Agent F1)  
**Date:** 2026-02-22  
**Plan reference:** [RAILWAY_3RD_PARTY_AUDIT_PLAN.md](RAILWAY_3RD_PARTY_AUDIT_PLAN.md) §4b, [RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md](RAILWAY_AUDIT_FOCUSED_AGENT_PROMPTS.md) F1  
**Contribution:** Report in own file per [AGENT_AUDIT_CONTRIBUTION.md](AGENT_AUDIT_CONTRIBUTION.md) §2. Proposed issues below; no fixes claimed.

---

## 1. Data flow traced

Pipeline entry: [deployment/railway/run-insider-detection.py](../../deployment/railway/run-insider-detection.py) runs migrations then [scripts/agents/run_insider_detection_pipeline.py](../../scripts/agents/run_insider_detection_pipeline.py). The pipeline runs three concurrent pieces:

1. **NewTraderDetector** — trade source (polling or realtime) and profiling
2. **FreshWalletSignalConverter** — DB only: `fresh_wallet_alerts` → `insider_trading_signals`
3. **InsiderSignalStrategy cache refresh** — DB only: reads `insider_trading_signals`

Only **NewTraderDetector** talks to 3rd parties. FreshWalletSignalConverter and InsiderSignalStrategy use only Postgres.

```mermaid
flowchart LR
  subgraph external [3rd party]
    Subgraph[Subgraph Goldsky/TheGraph]
    Alchemy[Alchemy Polygon WSS]
    DataAPI[Polymarket Data API]
  end
  subgraph pipeline [Insider pipeline]
    NTD[NewTraderDetector]
    FWS[FreshWalletSignalConverter]
    ISS[InsiderSignalStrategy]
  end
  DB[(Postgres)]
  Subgraph -->|polling trade source| NTD
  Alchemy -->|realtime trade source| NTD
  DataAPI -->|profiling get_user_positions| NTD
  NTD -->|wallet_trades fresh_wallet_alerts| DB
  DB --> FWS
  FWS -->|insider_trading_signals| DB
  DB --> ISS
```

---

## 2. 3rd party services used by insider detection

| Service | Purpose | Required vs optional | Used in code path |
|--------|--------|----------------------|--------------------|
| **Subgraph (Goldsky or The Graph)** | Source of on-chain order-fill events for **polling mode** | **Required for polling** when `wallet_trades` has no recent rows | [new_trader_detector.py](../../src/polytrader/analytics/new_trader_detector.py): `_fetch_recent_trades()` → `_fetch_from_subgraph()` → `PolymarketSubgraphClient.query_order_filled_events()` (subgraph type `"orders"` → Goldsky orderbook subgraph or The Graph) |
| **Alchemy (Polygon WebSocket)** | Real-time trade stream for **realtime mode** | **Optional** | [run_insider_detection_pipeline.py](../../scripts/agents/run_insider_detection_pipeline.py) passes `POLYGON_WSS_URL` / `ALCHEMY_API_KEY`; [new_trader_detector.py](../../src/polytrader/analytics/new_trader_detector.py) `run_realtime()` uses `PolygonEventSubscriber(wss_url)`. Without it, pipeline falls back to polling (script line 364–371). |
| **Polymarket Data API** | Profiling new traders: positions, PnL, “worth tracking” | **Optional for detection-only**; **required for full pipeline** (profiling, whale add) | [new_trader_detector.py](../../src/polytrader/analytics/new_trader_detector.py): `_profile_candidate()` → `DataClient.get_user_positions()` |

**Not used by insider pipeline:** CLOB API, Gamma API, RTDS, CLOB WebSocket (see [EXTERNAL_SERVICES.md](../EXTERNAL_SERVICES.md)).

---

## 3. Polling vs realtime

- **Polling:** `NewTraderDetector.run()` → `poll_and_detect()` → `_fetch_recent_trades()`. Tries `_fetch_from_database(cutoff_time)` first; if no rows, calls `_fetch_from_subgraph(cutoff_time)`. So **we need at least one of**: (1) something else filling `wallet_trades` (e.g. another collector), or (2) **subgraph** for polling-only insider detection.
- **Realtime:** `run_realtime(wss_url, on_fallback)` uses [PolygonEventSubscriber](../../src/polytrader/data/polygon/event_subscriber.py) (Alchemy WSS, `eth_subscribe`). On repeated failure (e.g. HTTP 429), `on_fallback` switches to polling. So **realtime is optional**; without Alchemy we still get detection via polling + subgraph.

---

## 4. Do we need a 3rd party service?

**Yes, for the current design.**

- **Trade source:** We need **some** external source of Polymarket on-chain trades (maker/taker, size, market). Options today:
  - **Subgraph (Goldsky or The Graph)** — used in polling; public Goldsky has no auth, The Graph needs `SUBGRAPH_API_KEY` and has rate limits (see [EXTERNAL_SERVICES.md](../EXTERNAL_SERVICES.md)).
  - **Polygon RPC (e.g. Alchemy) WebSocket** — used in realtime; lower latency, subject to Alchemy rate limits (fallback to polling is implemented).
- **Profiling:** **Data API** is the only implemented source for `get_user_positions` (PnL, win rate). Without it we still detect new wallets and write `fresh_wallet_alerts`, but we do not profile or add to whale tracking.

So:

- **Minimum 3rd party:** one **trade source** — either subgraph (polling) or Alchemy (realtime). We need at least one to get trades.
- **Full value:** subgraph or Alchemy **plus** Data API for profiling.

---

## 5. Alternatives and tradeoffs

| Alternative | Tradeoff |
|-------------|----------|
| **Data API only for trades** | Data API in [EXTERNAL_SERVICES.md](../EXTERNAL_SERVICES.md) exposes `/trades`, `/positions`; it is not documented as a source of **all** order-fill events by address. Subgraph/on-chain is the documented source for on-chain order fills. Using Data API as sole trade source would require verifying it exposes the same coverage and would tie us to Polymarket’s API, not on-chain. |
| **Subgraph only (no Alchemy)** | Works: polling mode with ~5 min latency (indexing delay). No Alchemy cost; no realtime. |
| **Alchemy only (no subgraph)** | Realtime works. If Alchemy fails and we fall back to polling, we still need subgraph (or DB with pre-filled `wallet_trades`) for polling path. So subgraph (or another trade source) is still needed as fallback unless we accept “no detection when Alchemy is down”. |
| **Another Polygon RPC (e.g. QuickNode, public RPC)** | Can replace Alchemy for realtime by setting `POLYGON_WSS_URL`. Same `eth_subscribe` contract logs; rate limits and reliability depend on provider. |
| **Skip profiling** | We could avoid Data API by not calling `_profile_candidate` (e.g. feature flag). We would lose win-rate, PnL, and “add to whale tracking”; detection and `fresh_wallet_alerts` would still work. |

---

## 6. Recommendation

- **Do we need a 3rd party?** **Yes.** We need at least one **trade source** (subgraph or Polygon WebSocket) to get on-chain order-fill data. Profiling is optional for “detect only” but required for the full pipeline (profiling + whale add).
- **Required today:** **Subgraph** (Goldsky or The Graph) for polling mode when DB has no recent trades; or **Alchemy** (or other Polygon WSS) if we run realtime and accept that fallback polling still depends on subgraph or pre-filled DB.
- **Optional:** **Alchemy** (realtime vs polling); **Data API** (profiling vs detection-only).
- **Production suggestion:** Keep subgraph as the canonical polling source; use Alchemy for realtime when available; use Data API for profiling. Document in runbook that disabling Data API or Alchemy only reduces functionality (no profiling or no realtime), but detection can still run on subgraph-only polling.

---

## 7. Proposed issues for Master Issue List

No new **code** issues (P0/P1/P2) were identified. This report is documentation and dependency mapping only.

| Proposed title | Area | Priority | Suggested test suite | Notes |
|----------------|------|----------|----------------------|-------|
| *(none)* | — | — | — | Runbook subsection "Insider detection service (3rd party dependencies)" was added in DEPLOYMENT_RUNBOOK.md as the only deliverable; no consolidator merge needed. |

If a consolidator prefers to track the runbook addition: **"Document insider detection 3rd party deps in runbook"** — area `docs`, priority P2/optional, verification: read DEPLOYMENT_RUNBOOK.md Appendix. Already implemented.
