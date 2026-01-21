# Polytrader Production Quick Start

**Last Updated**: 2026-01-20  
**Status**: ✅ Production Ready

---

## 🚀 Quick Start (5 Minutes)

### Prerequisites
- PostgreSQL 14+
- Python 3.11+
- 4GB RAM
- Polymarket API credentials

### 1. Clone & Setup

```bash
git clone https://github.com/your-org/polytrader.git
cd polytrader
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. Configure

Create `.env`:

```env
DATABASE_URL=postgresql://user:password@localhost:5432/polytrader
BROKER_API_KEY=your_key
BROKER_API_SECRET=your_secret
BROKER_API_PASSPHRASE=your_passphrase
PRIVATE_KEY=your_wallet_key
ENABLE_LIVE_TRADING=false  # Start with paper trading!
```

### 3. Initialize Database

```bash
alembic upgrade head
python scripts/unified_backfill.py --limit 100
```

### 4. Start Services

```bash
# Terminal 1: API Server
uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000

# Terminal 2: Trading Loop
python -m polytrader.orchestration.trading_loop
```

### 5. Verify

```bash
# Check health
curl http://localhost:8000/health/

# Expected: {"status": "healthy", ...}
```

---

## 📊 Health Monitoring

### Health Check Endpoints

```bash
# Overall health
curl http://localhost:8000/health/

# Database health
curl http://localhost:8000/health/database

# API health
curl http://localhost:8000/health/apis

# Kubernetes probes
curl http://localhost:8000/health/ready
curl http://localhost:8000/health/live
```

### Prometheus Metrics

```bash
curl http://localhost:8000/api/metrics
```

---

## 🔧 Common Operations

### Check System Status

```bash
# Database connection pool
curl http://localhost:8000/health/database | jq '.pool'

# API circuit breakers
curl http://localhost:8000/health/apis | jq

# Agent status
curl http://localhost:8000/api/agents/competition/status
```

### View Logs

```bash
tail -f logs/polytrader.log
```

### Restart Services

```bash
# Systemd
sudo systemctl restart polytrader-api polytrader-trading

# Docker
docker-compose restart
```

---

## 🚨 Troubleshooting

### Issue: "Connection refused"

**Solution**: Check database is running
```bash
psql $DATABASE_URL -c "SELECT 1"
```

### Issue: "Circuit breaker open"

**Solution**: Wait 60 seconds or check API status
```bash
curl http://localhost:8000/health/apis
```

### Issue: "High memory usage"

**Solution**: Restart application
```bash
sudo systemctl restart polytrader-api polytrader-trading
```

---

## 📚 Documentation

- **Full Deployment Guide**: `docs/DEPLOYMENT_RUNBOOK.md`
- **Architecture**: `docs/ARCHITECTURE_DIAGRAMS.md`
- **Engineering Review**: `docs/CTO_ENGINEERING_REVIEW_COMPLETE.md`
- **Environment Variables**: `docs/ENVIRONMENT_VARIABLES.md`

---

## 🎯 Production Checklist

Before going live:

- [ ] Database backups configured
- [ ] Monitoring alerts set up
- [ ] Health checks passing
- [ ] Load testing completed
- [ ] Rollback procedure tested
- [ ] Team trained on runbook
- [ ] `ENABLE_LIVE_TRADING=false` initially

---

## 📞 Support

**Documentation**: `docs/`  
**Issues**: GitHub Issues  
**Emergency**: See `docs/DEPLOYMENT_RUNBOOK.md` for contacts

---

**Version**: 1.0  
**System Status**: ✅ Production Ready  
**Grade**: A- (Excellent)
