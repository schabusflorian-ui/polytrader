# API Keys Quick Reference Card

## 🎯 Essential Keys (Get These First)

### 1. NewsAPI (Free - Recommended First Step)
```bash
ENABLE_NEWS_FEEDS=true
NEWS_API_KEY="your-key-here"
```
**Get it**: https://newsapi.org → Sign up → Copy key
**Free tier**: 100 requests/day (sufficient for testing)

### 2. Reddit API (Free - Easy Setup)
```bash
ENABLE_SOCIAL_SENTIMENT=true
REDDIT_CLIENT_ID="your-client-id"
REDDIT_CLIENT_SECRET="your-secret"
```
**Get it**: https://www.reddit.com/prefs/apps → Create app → Copy credentials
**Free tier**: 60 requests/minute (always free)

### 3. Kalshi API (Optional - For Arbitrage)
```bash
ENABLE_CROSS_PLATFORM=true
KALSHI_API_KEY="your-key-here"
```
**Get it**: https://kalshi.com → Settings → API Access
**Note**: Requires KYC verification

---

## 📋 .env Template

```bash
# Database
DATABASE_URL="sqlite:///polytrader.db"

# Paper Trading (No API needed)
PAPER_TRADING=true
ENABLE_LIVE_TRADING=false

# Alternative Data
ENABLE_NEWS_FEEDS=true
NEWS_API_KEY="your-newsapi-key"

ENABLE_SOCIAL_SENTIMENT=true
REDDIT_CLIENT_ID="your-reddit-client-id"
REDDIT_CLIENT_SECRET="your-reddit-secret"

ENABLE_CROSS_PLATFORM=false  # Set true if you have Kalshi
KALSHI_API_KEY=""  # Optional
```

---

## 🚀 Test Your Setup

```bash
# 1. Add keys to .env file
nano .env

# 2. Run 30-minute test
./launch_phase1.sh --quick

# 3. Check logs
tail -f logs/polytrader.log
```

---

## 💰 Cost: $0/month to Start

All required APIs have free tiers that are sufficient for testing and light production use.

**Upgrade only if you need**:
- NewsAPI Pro ($449/mo) - For real-time news (<15 min delay)
- Everything else stays free!

---

## ⚡ Priority Order

1. **NewsAPI** (5 min setup, immediate value)
   - Real-time news sentiment
   - Entity extraction for markets
   - High signal quality

2. **Reddit API** (5 min setup, good for trending)
   - Social sentiment tracking
   - Community discussions
   - Momentum indicators

3. **Kalshi API** (15 min setup with KYC, arbitrage only)
   - Cross-platform arbitrage
   - Price discrepancy alerts
   - Advanced traders only

---

## 🆘 Quick Troubleshooting

**No data collected?**
```bash
# Check if enabled
grep ENABLE_ .env | grep true

# Should see at least:
ENABLE_NEWS_FEEDS=true
```

**API errors?**
```bash
# Verify keys are set
env | grep API_KEY
env | grep REDDIT

# Should show your keys (not empty)
```

**Need help?**
See full guide: `API_KEYS_GUIDE.md`
