# Redis Shared Cache Deployment Guide

## Overview

This guide covers deploying Redis as a shared cache for all Polytrader services on Railway.

**Expected Savings:** $140-230/month (reduces per-service memory usage by ~100-150MB each)

---

## Pre-Deployment Checklist

- [ ] Verify `redis>=5.0.0` in pyproject.toml
- [ ] Verify `redis.nixpacks.toml` exists in project root
- [ ] Verify Redis service configuration in `railway.toml`
- [ ] Review current service memory allocations

---

## Deployment Steps

### Step 1: Deploy Redis Service

1. Push code changes to trigger Railway deployment
2. Railway will automatically detect and deploy the new `redis` service
3. Wait for Redis service to show "Active" status (~2-3 minutes)

### Step 2: Get Redis Connection Details

In Railway Dashboard:
1. Click on the `redis` service
2. Go to "Variables" tab
3. Note the internal hostname: `redis.railway.internal`
4. If using Railway Redis plugin instead, copy the provided credentials

### Step 3: Configure Services to Use Redis

For **each service** that should use Redis cache, add this environment variable in Railway Dashboard:

```bash
CACHE_TYPE=redis
```

**Note:** The app auto-detects Railway's Redis variables (`REDISHOST`, `REDISPORT`, `REDIS_PASSWORD`).
If using Railway's Redis plugin, the connection variables are injected automatically.

**Services to configure:**
- [ ] paper-trading
- [ ] factor-calculation
- [ ] data-collection
- [ ] api
- [ ] insider-detection
- [ ] orderbook-collection
- [ ] polytrader-whales
- [ ] whale-monitoring
- [ ] polytrader-intelligence

### Step 4: Staged Rollout (Recommended)

Deploy one service at a time to minimize risk:

1. **Start with `api` service** (lowest traffic impact)
   - Add environment variables
   - Redeploy
   - Monitor for 15 minutes
   - Check `/health/live` endpoint

2. **Then `factor-calculation`** (medium impact)
   - Add environment variables
   - Redeploy
   - Monitor for 30 minutes

3. **Then `paper-trading`** (highest impact)
   - Add environment variables
   - Redeploy
   - Monitor for 1 hour
   - Verify trading signals still generating

4. **Finally, remaining services**

---

## Verification

### Check Redis is Working

```bash
# From any service logs, look for:
# "redis_cache_initialized" - Success
# "redis_fallback_to_memory" - Fallback (investigate)
```

### Monitor Cache Performance

Check the API health endpoint:
```bash
curl https://your-api.railway.app/health/cache
```

Expected response:
```json
{
  "healthy": true,
  "type": "redis",
  "stats": {
    "connected_clients": 5,
    "used_memory": "45.2M",
    "keyspace_hits": 12345,
    "keyspace_misses": 234
  }
}
```

### Verify Memory Reduction

After 24 hours, check Railway metrics:
- Each service should show reduced memory usage
- Total memory cost should decrease by $3-5/day

---

## Rollback Procedure

If issues occur:

### Quick Rollback (Per Service)
1. Go to affected service in Railway Dashboard
2. Change `CACHE_TYPE=memory`
3. Redeploy
4. Service will use in-memory cache immediately

### Full Rollback
1. Set `CACHE_TYPE=memory` for all services
2. Redeploy all services
3. Optionally disable Redis service (set replicas=0)

**Rollback time:** ~5 minutes per service

---

## Troubleshooting

### Redis Connection Failed
```
Error: redis_connection_failed
```
**Cause:** Redis service not running or network issue
**Fix:** Check Redis service status in Railway Dashboard

### High Cache Miss Rate
```
Cache hit rate < 50%
```
**Cause:** TTL too short or cache size too small
**Fix:** Increase `--maxmemory` in redis startCommand

### Memory Exhaustion
```
Redis OOM error
```
**Cause:** Cache size exceeded limit
**Fix:** Redis LRU eviction should handle this automatically. If not, increase memory allocation.

---

## Configuration Reference

### Redis Service Settings (railway.toml)
```toml
[services.resources]
memory = 384   # 384MB (256MB data + overhead)
cpu = 0.25     # Redis is memory-bound
```

### Redis Server Options
```bash
--maxmemory 256mb        # Max memory for data
--maxmemory-policy allkeys-lru  # Evict least-recently-used keys
--appendonly yes         # Persistence (survives restarts)
--protected-mode no      # Allow connections from services
--bind 0.0.0.0           # Listen on all interfaces
```

### Application Cache Settings
```python
# src/polytrader/core/config.py
cache_type: "redis"      # Enable Redis
redis_host: str          # Hostname
redis_port: 6379         # Default port
redis_password: str      # Optional
cache_default_ttl: 60    # Seconds
```

---

## Cost Analysis

| Metric | Before | After | Savings |
|--------|--------|-------|---------|
| paper-trading memory | 1536MB | 1024MB | $0.80/day |
| factor-calculation memory | 1536MB | 1024MB | $0.80/day |
| data-collection memory | 768MB | 512MB | $0.40/day |
| Other services (6) | ~2500MB | ~1800MB | $1.20/day |
| Redis service | 0MB | 384MB | -$0.13/day |
| **Net Daily Savings** | - | - | **~$3-4/day** |
| **Net Monthly Savings** | - | - | **~$90-120/month** |

*Additional savings from service right-sizing not included*

---

## Future Optimizations

After Redis is stable:

1. **Reduce service memory allocations** further based on observed usage
2. **Tune Redis maxmemory** based on actual cache size needs
3. **Enable Redis persistence** if cache warm-up time is critical
4. **Consider Redis Cluster** if scaling to multiple regions
