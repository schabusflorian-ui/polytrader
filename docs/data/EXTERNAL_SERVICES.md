# External Services

Ground truth list of all external APIs used by Polytrader, documented from actual code.

*Auto-generated from code on 2026-02-20*

---

## Polymarket APIs

### CLOB API (Trading)
- **URL**: `https://clob.polymarket.com`
- **Purpose**: Order placement, cancellation, orderbook data, price queries
- **Authentication**: HMAC signature with API Key + Secret + Passphrase
- **Env Vars**: `BROKER_API_KEY`, `BROKER_API_SECRET`, `BROKER_API_PASSPHRASE`
- **Rate Limits**: 15 requests/second (burst: 30)
- **Used By**: `src/polytrader/data/polymarket/clob_client.py`
- **Key Endpoints**:
  - `POST /order` - Place order
  - `DELETE /order/{id}` - Cancel order
  - `GET /book?token_id=` - Get orderbook
  - `GET /price` - Get price
  - `GET /prices-history` - Historical prices (public)
  - `GET /data/trades` - Historical trades (requires L2 auth)

### Gamma API (Market Metadata)
- **URL**: `https://gamma-api.polymarket.com`
- **Purpose**: Market discovery, metadata, categories, outcomes
- **Authentication**: None (public)
- **Rate Limits**: 10 requests/second (burst: 20)
- **Used By**: `src/polytrader/data/polymarket/gamma_client.py`
- **Key Endpoints**:
  - `GET /events` - List events/markets
  - `GET /markets` - Active markets
  - `GET /markets/{id}` - Market details
  - `GET /categories` - Market categories

### Data API (User Data & Historical)
- **URL**: `https://data-api.polymarket.com`
- **Purpose**: User positions, trades, portfolio, leaderboard
- **Authentication**: Bearer token (optional)
- **Rate Limits**: 10 requests/second (burst: 20)
- **Used By**: `src/polytrader/data/polymarket/data_client.py`
- **Key Endpoints**:
  - `GET /positions?user=` - User positions
  - `GET /trades` - Trade history
  - `GET /portfolio` - Portfolio summary
  - `GET /leaderboard` - Platform leaderboard

### Real-Time Data Service (WebSocket)
- **URL**: `wss://rtds.polymarket.com`
- **Purpose**: Real-time price streams, orderbook updates, trade notifications
- **Authentication**: None (public)
- **Used By**: `src/polytrader/data/polymarket/rtds_client.py`
- **Endpoints**:
  - `wss://rtds.polymarket.com/crypto-prices`
  - `wss://rtds.polymarket.com/orderbook`
  - `wss://rtds.polymarket.com/trades`

### CLOB WebSocket (Order Updates)
- **URL**: `wss://ws-subscriptions-clob.polymarket.com`
- **Purpose**: Real-time order status updates
- **Authentication**: API credentials
- **Used By**: `src/polytrader/data/polymarket/websocket_client.py`

---

## Blockchain Infrastructure

### The Graph Subgraph (On-Chain Data)

Supports two providers:

#### Goldsky (Default, Public)
- **URLs**:
  - Positions: `https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/positions-subgraph/0.0.7/gn`
  - PnL: `https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/pnl-subgraph/0.0.14/gn`
  - Activity: `https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/activity-subgraph/0.0.4/gn`
  - Orderbook: `https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/orderbook-subgraph/0.0.1/gn`
  - Open Interest: `https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/oi-subgraph/0.0.6/gn`
- **Authentication**: None (public, no rate limit guarantees)

#### The Graph Network (Production)
- **URL Pattern**: `https://gateway.thegraph.com/api/{API_KEY}/subgraphs/id/{SUBGRAPH_ID}`
- **Subgraph IDs**:
  - Activity: `Bx1W4S7kDVxs9gC3s2G6DS8kdNBJNVhMviCtin2DiBp`
  - PnL: `6c58N5U4MtQE2Y8njfVrrAfRykzfqajMGeTMEvMmskVz`
  - Open Interest: `ELaW6RtkbmYNmMMU6hEPsghG9Ko3EXSmiRkH855M4qfF`
  - Main: `81Dm16JjuFSrqz813HysXoUPvzTwE7fsfPk2RTf66nyC`
- **Authentication**: API Key required
- **Env Vars**: `SUBGRAPH_API_KEY`
- **Rate Limits**: Free tier 100k queries/month
- **Used By**: `src/polytrader/data/polymarket/subgraph_client.py`

### Alchemy (Polygon RPC)
- **HTTPS URL**: `https://polygon-mainnet.g.alchemy.com/v2/{KEY}`
- **WebSocket URL**: `wss://polygon-mainnet.g.alchemy.com/v2/{KEY}`
- **Purpose**: Real-time blockchain events, trade detection
- **Authentication**: API Key
- **Env Vars**: `ALCHEMY_API_KEY`, `ALCHEMY_POLYGON_HTTPS_URL`, `ALCHEMY_POLYGON_WSS_URL`
- **Used By**: `src/polytrader/data/polygon/event_subscriber.py`

---

## Monitoring & Alerting

### Slack (Alerts)
- **Purpose**: Alert delivery for trading events, risk warnings, system issues
- **Authentication**: Webhook URL
- **Env Vars**: `SLACK_WEBHOOK_URL`
- **Status**: Optional (configured via `slack_alerts_enabled`)
- **Used By**: `src/polytrader/monitoring/alert_delivery.py`

---

## Optional Data Sources

### NewsAPI (News Sentiment)
- **URL**: `https://newsapi.org/v2`
- **Purpose**: News article collection for sentiment analysis
- **Authentication**: API Key
- **Env Vars**: `NEWS_API_KEY`, `ENABLE_NEWS_FEEDS`
- **Rate Limits**: Free tier 100 requests/day
- **Status**: Optional feature
- **Used By**: `src/polytrader/data/alternative/news_collector.py`

### Reddit API (Social Sentiment)
- **Purpose**: Social sentiment from subreddit monitoring
- **Authentication**: OAuth2 (Client ID + Secret)
- **Env Vars**: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_SUBREDDITS`
- **Rate Limits**: 60 requests/minute (free)
- **Status**: Optional feature (requires `praw` package)
- **Used By**: `src/polytrader/data/alternative/reddit_collector.py`

### Kalshi API (Cross-Platform Arbitrage)
- **REST URL**: `https://trading-api.kalshi.com`
- **WebSocket URL**: `wss://trading-api.kalshi.com/trade-api/ws/v2`
- **Purpose**: Cross-platform price comparison and arbitrage signals
- **Authentication**: API Key
- **Env Vars**: `KALSHI_API_KEY`, `ENABLE_CROSS_PLATFORM`
- **Status**: Optional feature (requires KYC on Kalshi)
- **Used By**: `src/polytrader/data/alternative/kalshi_client.py`, `src/polytrader/strategy/arbitrage_signals.py`

---

## Environment Variable Reference

### Required for Trading

| Variable | Description |
|----------|-------------|
| `BROKER_API_KEY` | Polymarket CLOB API key |
| `BROKER_API_SECRET` | Polymarket CLOB API secret |
| `BROKER_API_PASSPHRASE` | Polymarket CLOB API passphrase |
| `BROKER_API_URL` | CLOB API URL (default: `https://clob.polymarket.com`) |

### Blockchain (Recommended)

| Variable | Description |
|----------|-------------|
| `SUBGRAPH_API_KEY` | The Graph API key for production rate limits |
| `ALCHEMY_API_KEY` | Alchemy key for real-time blockchain events |

### Monitoring (Recommended)

| Variable | Description |
|----------|-------------|
| `SLACK_WEBHOOK_URL` | Slack webhook for alert delivery |

### Alternative Data (Optional)

| Variable | Description |
|----------|-------------|
| `NEWS_API_KEY` | NewsAPI.org key |
| `REDDIT_CLIENT_ID` | Reddit OAuth client ID |
| `REDDIT_CLIENT_SECRET` | Reddit OAuth client secret |
| `REDDIT_SUBREDDITS` | Comma-separated subreddits to monitor |
| `KALSHI_API_KEY` | Kalshi API key |

### Feature Flags

| Variable | Default | Description |
|----------|---------|-------------|
| `PAPER_TRADING` | `true` | Use paper trading instead of live CLOB |
| `ENABLE_NEWS_FEEDS` | `false` | Enable NewsAPI collection |
| `ENABLE_SOCIAL_SENTIMENT` | `false` | Enable Reddit monitoring |
| `ENABLE_CROSS_PLATFORM` | `false` | Enable Kalshi integration |
| `SUBGRAPH_ENABLED` | `true` | Enable subgraph queries |

---

## Fallback Behavior

| Service | Fallback When Unavailable |
|---------|---------------------------|
| CLOB API | Paper trading mode (if `PAPER_TRADING=true`) |
| Gamma API | Circuit breaker opens, use cached data |
| Data API | Circuit breaker opens, use cached data |
| Subgraph (The Graph) | Falls back to Goldsky (public) |
| Alchemy WebSocket | Falls back to polling mode |
| Slack | Alerts logged locally only |
| NewsAPI | Feature disabled, no news signals |
| Reddit | Feature disabled, no social signals |
| Kalshi | Feature disabled, no arbitrage signals |

---

## Circuit Breaker Configuration

All external APIs use circuit breakers to prevent cascading failures:

| API | Failure Threshold | Timeout | Recovery |
|-----|-------------------|---------|----------|
| CLOB API | 3 failures | 30s | Auto-recover |
| Gamma API | 10 failures | 60s | Auto-recover |
| Data API | 10 failures | 60s | Auto-recover |

---

## Rate Limiter Configuration

Built-in token bucket rate limiters prevent API throttling:

| API | Rate (req/s) | Burst Capacity |
|-----|--------------|----------------|
| CLOB API | 15 | 30 |
| Gamma API | 10 | 20 |
| Data API | 10 | 20 |

---

## Source Files

| Component | File Path |
|-----------|-----------|
| CLOB Client | `src/polytrader/data/polymarket/clob_client.py` |
| Gamma Client | `src/polytrader/data/polymarket/gamma_client.py` |
| Data Client | `src/polytrader/data/polymarket/data_client.py` |
| Subgraph Client | `src/polytrader/data/polymarket/subgraph_client.py` |
| WebSocket Client | `src/polytrader/data/polymarket/websocket_client.py` |
| RTDS Client | `src/polytrader/data/polymarket/rtds_client.py` |
| Polygon Events | `src/polytrader/data/polygon/event_subscriber.py` |
| Alert Delivery | `src/polytrader/monitoring/alert_delivery.py` |
| News Collector | `src/polytrader/data/alternative/news_collector.py` |
| Reddit Collector | `src/polytrader/data/alternative/reddit_collector.py` |
| Kalshi Client | `src/polytrader/data/alternative/kalshi_client.py` |
| Execution Service | `src/polytrader/execution/polymarket/execution_service.py` |
