# Rate Limiting Architecture

## Overview

Polytrader uses a **global rate limiter registry** pattern to coordinate API request rates across multiple client instances. This prevents collective rate limit violations when multiple services or threads make concurrent API calls.

## Architecture

### Global Registry Pattern

```python
# src/polytrader/core/rate_limiter.py

_RATE_LIMITER_REGISTRY: dict[str, TokenBucketRateLimiter] = {}
_REGISTRY_LOCK = Lock()

def get_rate_limiter(name: str, rate: float, capacity: int) -> TokenBucketRateLimiter:
    """Get or create a named rate limiter from the global registry."""
    with _REGISTRY_LOCK:
        if name not in _RATE_LIMITER_REGISTRY:
            _RATE_LIMITER_REGISTRY[name] = TokenBucketRateLimiter(
                rate=rate, capacity=capacity, name=name
            )
        return _RATE_LIMITER_REGISTRY[name]
```

### Rate Limiter Instances

| Name | Rate | Capacity | Purpose |
|------|------|----------|---------|
| `clob_api` | 15.0 req/s | 30 tokens | CLOB API (trading, orderbook) |
| `gamma_api` | 5.0 req/s | 10 tokens | Gamma API (market discovery) - Reduced to avoid Cloudflare blocking |
| `data_api` | 10.0 req/s | 20 tokens | Data API (user data) |

### Sharing Behavior

**Within the same process:**
```python
# Multiple clients share the same rate limiter
client1 = GammaClient()  # Creates "gamma_api" limiter
client2 = GammaClient()  # Reuses SAME "gamma_api" limiter

assert client1.rate_limiter is client2.rate_limiter  # True ✓
```

**Across different processes (Railway pods):**
```python
# Each process has its own independent registry
Pod 1: gamma_client → gamma_api limiter (instance 1)
Pod 2: gamma_client → gamma_api limiter (instance 2)
```

The registry is **process-local**, not distributed. Each Railway service has independent rate limiters.

---

## Benefits

### 1. **Prevents Collective Rate Limiting**
Before: 5 independent `GammaClient` instances × 10 req/s = 50 req/s total → **429 errors**
After: 5 clients share 1 limiter @ 10 req/s = 10 req/s total → **No 429 errors** ✓

### 2. **Coordinates Across Threads**
Within a service, multiple threads coordinate through the shared limiter:
```python
# Thread 1: Trading loop
clob_client.place_order(...)  # Acquires from shared limiter

# Thread 2: Market discovery
clob_client.get_orderbook(...)  # Waits for tokens from same limiter
```

### 3. **Prevents Bursts**
Token bucket algorithm refills at constant rate, preventing short bursts that trigger rate limits:
```
Burst:  10, 10, 10, 0, 0, 0 req/s → REJECTED (30 req in 3s)
Smooth: 5,  5,  5,  5, 5, 5 req/s → ACCEPTED (30 req in 6s)
```

---

## Limitations

### 1. **Process-Local Only**
Rate limiters **do not coordinate across Railway services**:
```
Pod 1 (api):          gamma_api (10 req/s)
Pod 2 (data-collection): gamma_api (10 req/s)
Pod 3 (paper-trading):  gamma_api (10 req/s)

Total: 30 req/s (not coordinated)
```

**Mitigation**: Each service stays under limits individually.

### 2. **Testing Complexity**
Tests share global state, requiring cleanup between tests:
```python
# tests/conftest.py
@pytest.fixture(autouse=True)
def reset_rate_limiters():
    clear_rate_limiter_registry()
    yield
    clear_rate_limiter_registry()
```

### 3. **No Priority System**
All requests treated equally (first-come-first-served):
```python
# Critical operation
client.place_order(...)  # Might wait

# Background operation (already holding tokens)
client.get_market_data(...)  # Blocks critical operation
```

**Future**: Consider priority-based rate limiting for critical operations.

---

## Usage

### API Clients

All Polymarket API clients use shared rate limiters:

```python
# src/polytrader/data/polymarket/gamma_client.py
class GammaClient:
    def __init__(self):
        # Uses shared "gamma_api" rate limiter
        self.rate_limiter = get_rate_limiter("gamma_api", rate=10.0, capacity=20)

    def get_markets(self, limit: int):
        # Acquire token before API call
        self.rate_limiter.acquire(tokens=1, blocking=True)
        response = self.client.get(...)
```

### Monitoring

Check rate limiter health via API endpoint:

```bash
curl http://localhost:8000/health/rate-limiters | jq
```

Response:
```json
{
  "ok": true,
  "status": "healthy",
  "limiters": {
    "gamma_api": {
      "available_tokens": 18.5,
      "rate": 10.0,
      "capacity": 20,
      "utilization_pct": 7.5,
      "status": "healthy"
    }
  }
}
```

**Status levels**:
- `healthy`: >= 50% tokens available
- `degraded`: 20-50% tokens available
- `critical`: < 20% tokens available

---

## Configuration

### Changing Rate Limits

To adjust rate limits, modify the client initialization:

```python
# src/polytrader/data/polymarket/gamma_client.py
self.rate_limiter = get_rate_limiter(
    "gamma_api",
    rate=15.0,  # Increase from 10 → 15 req/s
    capacity=30  # Increase from 20 → 30 tokens
)
```

**Note**: First instance to call `get_rate_limiter()` sets the parameters. Subsequent calls with different parameters are ignored (uses existing limiter).

### Adding New Rate Limiters

```python
# Create a new named limiter
websocket_limiter = get_rate_limiter(
    name="websocket_api",
    rate=5.0,  # 5 connections/s
    capacity=10
)

# Acquire token before connecting
websocket_limiter.acquire(blocking=True)
connect_to_websocket()
```

---

## Troubleshooting

### Issue: Tests Failing with Rate Limit Errors

**Cause**: Shared global state between tests.

**Solution**: Add reset fixture to `tests/conftest.py`:
```python
@pytest.fixture(autouse=True)
def reset_rate_limiters():
    clear_rate_limiter_registry()
    yield
    clear_rate_limiter_registry()
```

### Issue: 429 Errors Still Occurring

**Possible causes**:
1. Multiple Railway services (each has independent limiters)
2. Rate limit set too high
3. Burst traffic exceeding capacity

**Diagnosis**:
```bash
# Check rate limiter utilization
curl http://localhost:8000/health/rate-limiters

# Monitor token availability
watch -n 1 'curl -s http://localhost:8000/health/rate-limiters | jq ".limiters"'
```

**Solutions**:
1. Lower rate limits
2. Increase request delays
3. Implement distributed rate limiting (Redis-based)

### Issue: Slow API Calls

**Cause**: Token starvation (all tokens consumed, requests waiting).

**Diagnosis**:
```bash
# Check available tokens
curl http://localhost:8000/health/rate-limiters | jq '.limiters[].available_tokens'
```

**Solution**:
- Reduce API call frequency
- Increase rate limit (if API allows)
- Implement priority-based rate limiting

---

## Future Enhancements

### 1. Distributed Rate Limiting

For cross-process coordination (multiple Railway pods):

```python
class RedisRateLimiter:
    """Redis-backed distributed rate limiter."""

    def acquire(self, tokens=1):
        # Use Redis INCR + EXPIRE for distributed token bucket
        current = redis.incr(f"rate_limit:{self.name}")
        if current == 1:
            redis.expire(f"rate_limit:{self.name}", 1)  # Reset every second
        return current <= self.rate
```

### 2. Priority-Based Rate Limiting

```python
class PriorityRateLimiter:
    """Rate limiter with priority queues."""

    def acquire(self, tokens=1, priority="normal"):
        # High-priority requests jump the queue
        if priority == "high":
            return self._acquire_high_priority(tokens)
        else:
            return self._acquire_normal(tokens)
```

**Use cases**:
- Order placement: HIGH
- Orderbook queries: MEDIUM
- Market discovery: LOW

### 3. Adaptive Rate Limiting

```python
class AdaptiveRateLimiter:
    """Adjusts rate based on 429 errors."""

    def on_429_error(self):
        # Reduce rate by 20%
        self.rate *= 0.8
        logger.warning("rate_limit_reduced", new_rate=self.rate)
```

---

## References

- **Implementation**: [src/polytrader/core/rate_limiter.py](../src/polytrader/core/rate_limiter.py)
- **Health Endpoint**: [src/polytrader/api/routes/health.py](../src/polytrader/api/routes/health.py)
- **Test Fixture**: [tests/conftest.py](../tests/conftest.py)
- **Retry Logic**: [src/polytrader/core/retry.py](../src/polytrader/core/retry.py)

---

## See Also

- [Circuit Breaker Pattern](./CIRCUIT_BREAKERS.md) - Fail-fast on repeated errors
- [API Clients](./API_CLIENTS.md) - Polymarket API client documentation
- [Architecture](../ARCHITECTURE.md) - Overall system architecture
