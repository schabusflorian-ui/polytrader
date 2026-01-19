# API Keys Configuration Guide

This guide explains all the API keys needed for the Polytrader platform, including the Alternative Data system.

## 🔑 Required API Keys Overview

The system has **two modes**:
- **Basic Mode**: Core trading functionality (Polymarket only)
- **Full Mode**: Core + Alternative Data (news, social, cross-platform)

---

## 📋 Configuration Methods

All API keys are configured via environment variables. You can set them in:

1. **`.env` file** (recommended for local development)
2. **Environment variables** (for production/Docker)

Example `.env` file location: `/Users/florianschabus/polytrader/.env`

---

## 🎯 BASIC MODE - Core Trading (Required)

### 1. Polymarket Trading API

**Purpose**: Execute trades on Polymarket

**Environment Variables**:
```bash
# Required for live trading
BROKER_API_KEY="your-polymarket-api-key"
BROKER_API_SECRET="your-polymarket-api-secret"
BROKER_API_PASSPHRASE="your-polymarket-passphrase"  # If required
BROKER_API_URL="https://api.polymarket.com"

# Polymarket username (for Data API access)
POLYMARKET_USERNAME="your-polymarket-username"
```

**How to Get**:
1. Create account at https://polymarket.com
2. Go to Settings → API Keys
3. Generate new API key with trading permissions
4. Save credentials securely (you won't see them again)

**Paper Trading Mode** (No API key needed):
```bash
PAPER_TRADING=true
ENABLE_LIVE_TRADING=false
```

### 2. Database Configuration

**Purpose**: Store market data, trades, signals

**Environment Variables**:
```bash
# PostgreSQL (recommended for production)
DATABASE_URL="postgresql://user:password@localhost:5432/polytrader"

# Or SQLite (for development/testing)
DATABASE_URL="sqlite:///polytrader.db"
```

---

## 🌟 FULL MODE - Alternative Data (Optional but Recommended)

### 3. NewsAPI - News Feed Collection

**Purpose**: Collect real-time news for sentiment analysis and market prediction

**Environment Variables**:
```bash
ENABLE_NEWS_FEEDS=true
NEWS_API_KEY="your-newsapi-key"
NEWS_UPDATE_INTERVAL_MINUTES=30  # How often to fetch news
```

**How to Get**:
1. Go to https://newsapi.org
2. Sign up for free account (Developer tier)
   - Free tier: 100 requests/day
   - Good for testing and light usage
3. Copy API key from dashboard

**Upgrade Options**:
- **Developer**: $449/month (unlimited requests, more sources)
- **Business**: Custom pricing (real-time news, priority support)

**Recommended Tier**: Start with free, upgrade if you need:
- More than 100 requests/day
- Real-time news (<15 min delay)
- More news sources

### 4. Reddit API - Social Sentiment

**Purpose**: Monitor Reddit for social sentiment and community discussions

**Environment Variables**:
```bash
ENABLE_SOCIAL_SENTIMENT=true
REDDIT_CLIENT_ID="your-reddit-client-id"
REDDIT_CLIENT_SECRET="your-reddit-client-secret"
REDDIT_SUBREDDITS=["polymarket", "politics", "worldnews"]  # Customize
SENTIMENT_UPDATE_INTERVAL_MINUTES=60  # How often to fetch posts
```

**How to Get**:
1. Go to https://www.reddit.com/prefs/apps
2. Create a new app:
   - **Name**: Polytrader Bot
   - **Type**: Script
   - **Redirect URI**: http://localhost:8080 (or any URL)
3. Copy:
   - **Client ID**: Under the app name
   - **Client Secret**: Click "secret" to reveal

**Rate Limits**:
- **Free**: 60 requests/minute
- Sufficient for most use cases
- Use `SENTIMENT_UPDATE_INTERVAL_MINUTES` to control frequency

**Recommended Subreddits**:
```python
# Politics & Prediction Markets
["polymarket", "PredictionMarkets", "politics", "worldnews"]

# Crypto & Finance
["CryptoCurrency", "wallstreetbets", "stocks"]

# Events & Trends
["news", "technology", "economics"]
```

### 5. Kalshi API - Cross-Platform Arbitrage

**Purpose**: Detect arbitrage opportunities between Polymarket and Kalshi

**Environment Variables**:
```bash
ENABLE_CROSS_PLATFORM=true
KALSHI_API_KEY="your-kalshi-api-key"
CROSS_PLATFORM_UPDATE_INTERVAL_MINUTES=5  # How often to check prices
ARBITRAGE_ALERT_THRESHOLD=0.05  # Minimum 5% spread to alert
```

**How to Get**:
1. Go to https://kalshi.com
2. Sign up for account
3. Go to Settings → API Access
4. Generate API key

**Note**: Kalshi requires KYC (identity verification) for API access

**Arbitrage Strategy**:
- System detects when same event has different prices on both platforms
- Example: "Will Bitcoin hit $100k?" - 60% on Polymarket, 55% on Kalshi
- Alert sent when spread > `ARBITRAGE_ALERT_THRESHOLD`

---

## 🔐 Security Best Practices

### 1. Never Commit API Keys

Add to `.gitignore`:
```bash
.env
.env.local
.env.production
```

### 2. Use Environment-Specific Files

```bash
.env.development   # Local development
.env.staging       # Staging environment
.env.production    # Production (encrypted)
```

### 3. Rotate Keys Regularly

- Polymarket API keys: Every 90 days
- NewsAPI: Every 180 days
- Reddit: Every year
- Kalshi: Every 90 days

### 4. Use Least Privilege

Only grant necessary permissions:
- **Polymarket**: Read + Trade (not Withdraw)
- **Reddit**: Read-only
- **NewsAPI**: Search + Headlines only
- **Kalshi**: Read + Trade (not Withdraw)

---

## 📊 Configuration Examples

### Example 1: Development (Paper Trading + News)

```bash
# .env.development

# Core
DATABASE_URL="sqlite:///polytrader.db"
ENVIRONMENT="development"
LOG_LEVEL="DEBUG"

# Paper Trading Mode
PAPER_TRADING=true
ENABLE_LIVE_TRADING=false

# Alternative Data
ENABLE_NEWS_FEEDS=true
NEWS_API_KEY="your-newsapi-key"
NEWS_UPDATE_INTERVAL_MINUTES=60

# Disable other features
ENABLE_SOCIAL_SENTIMENT=false
ENABLE_CROSS_PLATFORM=false
```

### Example 2: Production (Full System)

```bash
# .env.production

# Core
DATABASE_URL="postgresql://user:password@prod-db:5432/polytrader"
ENVIRONMENT="production"
LOG_LEVEL="INFO"

# Live Trading
PAPER_TRADING=false
ENABLE_LIVE_TRADING=true
BROKER_API_KEY="your-polymarket-api-key"
BROKER_API_SECRET="your-polymarket-api-secret"
BROKER_API_URL="https://api.polymarket.com"
POLYMARKET_USERNAME="your-username"

# Alternative Data (All Enabled)
ENABLE_NEWS_FEEDS=true
NEWS_API_KEY="your-newsapi-key"
NEWS_UPDATE_INTERVAL_MINUTES=30

ENABLE_SOCIAL_SENTIMENT=true
REDDIT_CLIENT_ID="your-reddit-client-id"
REDDIT_CLIENT_SECRET="your-reddit-client-secret"
REDDIT_SUBREDDITS=["polymarket", "politics", "worldnews"]
SENTIMENT_UPDATE_INTERVAL_MINUTES=60

ENABLE_CROSS_PLATFORM=true
KALSHI_API_KEY="your-kalshi-api-key"
CROSS_PLATFORM_UPDATE_INTERVAL_MINUTES=5
ARBITRAGE_ALERT_THRESHOLD=0.05

# Quality Thresholds
MIN_NEWS_CREDIBILITY=0.5
MIN_SOCIAL_CREDIBILITY=0.3
MIN_ENGAGEMENT_THRESHOLD=10
CROSS_VALIDATION_MIN_SOURCES=2
MIN_SIGNAL_QUALITY_SCORE=0.6
```

### Example 3: Testing (No External APIs)

```bash
# .env.test

DATABASE_URL="sqlite:///test_polytrader.db"
ENVIRONMENT="development"
LOG_LEVEL="DEBUG"

# All features disabled for isolated testing
PAPER_TRADING=true
ENABLE_LIVE_TRADING=false
ENABLE_NEWS_FEEDS=false
ENABLE_SOCIAL_SENTIMENT=false
ENABLE_CROSS_PLATFORM=false
```

---

## 🚀 Quick Start Checklist

### Minimum Setup (Core Trading Only)
- [ ] Create `.env` file
- [ ] Set `DATABASE_URL`
- [ ] Set `PAPER_TRADING=true` (or get Polymarket API keys)
- [ ] Run migrations: `python -m polytrader.data.storage.migrations apply`
- [ ] Start backend: `./start_backend.sh`

### Full Setup (Alternative Data)
- [ ] Complete minimum setup above
- [ ] Get NewsAPI key (free tier OK)
- [ ] Get Reddit API credentials (free)
- [ ] Optionally get Kalshi API key
- [ ] Update `.env` with all keys
- [ ] Test collection: `python scripts/test_alternative_data.py`
- [ ] Monitor quality: `python scripts/monitor_alternative_data.py`

---

## 🧪 Testing Your Configuration

### 1. Validate Environment Variables

```bash
python -c "from polytrader.core.config import get_settings; s = get_settings(); print('✅ Config loaded successfully')"
```

### 2. Test Database Connection

```bash
python -c "from polytrader.data.storage import get_database; db = get_database(); print('✅ Database connected')"
```

### 3. Test Alternative Data (if enabled)

```bash
# Test news collection
python scripts/test_alternative_data.py

# Monitor real-time collection
python scripts/monitor_alternative_data.py
```

### 4. Run Full System Test

```bash
# 30-minute integration test
./launch_phase1.sh --quick
```

---

## 📈 Cost Breakdown

### Free Tier (Recommended for Starting)

| Service | Free Tier | Limitations |
|---------|-----------|-------------|
| **Polymarket** | ✅ Free | Transaction fees only (~2%) |
| **NewsAPI** | ✅ 100 req/day | 1-day delay on news |
| **Reddit** | ✅ 60 req/min | Rate limit only |
| **Kalshi** | ✅ Free | Transaction fees only |
| **PostgreSQL** | ✅ Self-hosted | Storage costs |
| **Total** | **$0/month** | Good for testing |

### Production Tier (High Volume)

| Service | Cost | Benefits |
|---------|------|----------|
| **Polymarket** | Transaction fees | Standard trading |
| **NewsAPI** | $449/month | Real-time news, unlimited |
| **Reddit** | Free | Same as free tier |
| **Kalshi** | Transaction fees | Standard trading |
| **PostgreSQL** | $20-50/month | Managed database (AWS RDS) |
| **Total** | **~$500/month** | Professional setup |

---

## 🔧 Troubleshooting

### "No alternative data collected"

**Cause**: API keys not set or features disabled

**Fix**:
```bash
# Check if features are enabled
grep "ENABLE_" .env

# Should see:
ENABLE_NEWS_FEEDS=true
ENABLE_SOCIAL_SENTIMENT=true
ENABLE_CROSS_PLATFORM=true
```

### "API rate limit exceeded"

**Cause**: Too frequent requests

**Fix**: Increase update intervals:
```bash
NEWS_UPDATE_INTERVAL_MINUTES=60  # Increase from 30
SENTIMENT_UPDATE_INTERVAL_MINUTES=120  # Increase from 60
```

### "Invalid API key"

**Cause**: Wrong key or expired

**Fix**:
1. Verify key is correct (no extra spaces)
2. Check if key is active in provider dashboard
3. Regenerate key if needed
4. Update `.env` file

### "Database connection failed"

**Cause**: Wrong `DATABASE_URL` or PostgreSQL not running

**Fix**:
```bash
# Check if PostgreSQL is running
pg_isready

# Or use SQLite for testing
DATABASE_URL="sqlite:///polytrader.db"
```

---

## 📞 Support & Resources

### Official Documentation
- **NewsAPI**: https://newsapi.org/docs
- **Reddit API**: https://www.reddit.com/dev/api
- **Kalshi API**: https://trading-api.readme.io/reference
- **Polymarket**: https://docs.polymarket.com

### Polytrader Docs
- **Setup Guide**: `/docs/ALTERNATIVE_DATA_IMPLEMENTATION_COMPLETE.md`
- **Integration Guide**: `/AGENT_16_INTEGRATION_GUIDE.md`
- **Quick Start**: `/AGENT_16_QUICK_START.md`
- **Troubleshooting**: `/TROUBLESHOOTING.md`

---

## ✅ Summary

### Minimum Required (Core Trading)
- Polymarket API key (or paper trading mode)
- Database (SQLite or PostgreSQL)

### Recommended for Production
- NewsAPI key (free tier sufficient to start)
- Reddit API credentials (always free)
- Kalshi API key (optional, for arbitrage)

### Next Steps
1. Create `.env` file with your keys
2. Run `./launch_phase1.sh --quick` to test
3. Monitor quality in logs
4. Scale up as needed

**Ready to start? Run:**
```bash
cp .env.example .env
nano .env  # Add your API keys
./launch_phase1.sh --quick
```
