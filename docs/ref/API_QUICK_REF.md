# External API Quick Reference

For full details see [`docs/POLYMARKET_API_GUIDE.md`](../POLYMARKET_API_GUIDE.md).

---

## Data API (PRIMARY data source)

Base: `https://data-api.polymarket.com`

| Endpoint | Purpose | Auth | Rate Limit |
|----------|---------|------|------------|
| `GET /trades?limit=1000&offset=0` | Real-time + historical trades | No | ~0.2s between requests |

Use this for: historical data, OHLCV construction, market discovery by activity, volume analysis.

---

## Gamma API (DISCOVERY)

Base: `https://gamma-api.polymarket.com`

| Endpoint | Purpose | Auth | Rate Limit |
|----------|---------|------|------------|
| `GET /events?active=true&closed=false&limit=100` | Active market discovery | No | 10 req/s burst 20 |
| `GET /markets?slug=<slug>` | Market details by slug | No | 10 req/s burst 20 |
| `GET /markets?id=<id>` | Market details by ID | No | 10 req/s burst 20 |
| `GET /sports` | Sports leagues | No | Normal |
| `GET /tags` | Market categories/tags | No | Normal |

Useful params: `series_id` (sports league), `tag_id` (category), `order`, `ascending`.

---

## CLOB API (TRADING & PRICES)

Base: `https://clob.polymarket.com`

| Endpoint | Purpose | Auth | Rate Limit |
|----------|---------|------|------------|
| `GET /price?token_id=<id>&side=buy` | Current price | No | 15 req/s burst 30 |
| `GET /book?token_id=<id>` | Orderbook (bids/asks) | No | 15 req/s burst 30 |
| `GET /midpoint?market=<id>&asset=<id>` | Midpoint price | No | 15 req/s burst 30 |
| `POST /order` | Place order | **Yes** | Authenticated |

---

## Do NOT Use

| Endpoint | Problem | Alternative |
|----------|---------|-------------|
| `CLOB /prices-history` with `interval` + `startTs/endTs` | `interval` silently overrides the time range. Also `fidelity=1` over 24h returns empty. **Resolved markets always return empty.** Open markets work if called correctly — see G-010. | Use `startTs`/`endTs` only (no `interval`), `fidelity≥5`, `market=<token_id>` only |
| `CLOB /markets` | Returns only old markets (2021-2024) | Gamma `/events?active=true&closed=false` |

---

## Internal API (api service)

### Health Endpoints
- `GET /health/live` — Liveness probe (used by Railway healthcheck)
- `GET /health/` — Comprehensive health (database, APIs, cache, WebSocket)
- `GET /health/cache` — Cache health and hit rates
- `GET /health/database` — Database circuit breaker status

### Key Routes
- `GET /api/strategies` — List all strategies
- `GET /api/strategies/{name}` — Strategy details
- `GET /api/unified-signals` — Active signals
- `GET /api/risk/portfolio` — Portfolio state
- `GET /api/risk/limits` — Risk limits
- `GET /api/performance/metrics` — P&L, Sharpe, win rate

### Data Collection Health (port 8001)
- `GET /health` — Overall health
- `GET /health/live` — Liveness probe
- `GET /health/websocket` — WebSocket connection status

---

## Data Model Hierarchy

```
Event (top-level question)
  +-- Market (tradable binary outcome)
      +-- Outcomes (Yes/No)
          +-- CLOB Token IDs (tradable tokens)
```

Key identifiers:
- `conditionId` (from /trades) = unique market hash
- `id` (from Gamma) = numeric market ID
- `clobTokenId` = unique token for each outcome
- Same slug can have two IDs — resolve via repository (see G-012 in GOTCHAS.md)
