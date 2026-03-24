# Error Handling Strategy

This document defines the error handling patterns, exception hierarchy, and best practices for error handling across the Polytrader system.

## Exception Hierarchy

```python
PolytraderError (base)
├── ConfigurationError
├── DataError
│   ├── DataNotFoundError
│   ├── DataValidationError
│   └── DataConnectionError
├── SignalError
│   ├── SignalGenerationError
│   └── SignalValidationError
├── RiskError
│   ├── RiskLimitExceededError
│   ├── PositionSizeError
│   └── ExposureLimitError
├── ExecutionError
│   ├── OrderRejectedError
│   ├── OrderTimeoutError
│   └── ExecutionFailedError
└── BrokerError
    ├── BrokerConnectionError
    ├── BrokerTimeoutError
    └── BrokerAuthenticationError
```

**Location**: `src/polytrader/core/exceptions.py`

## Exception Usage Guidelines

### When to Use Each Exception

| Exception | Use When | Example |
|-----------|----------|---------|
| `ConfigurationError` | Configuration is invalid or missing | Missing API keys, invalid settings |
| `DataError` | Data-related issues | Market not found, invalid data format |
| `DataNotFoundError` | Requested data doesn't exist | Market ID not in database |
| `DataValidationError` | Data fails validation | Invalid price, missing required field |
| `DataConnectionError` | Cannot connect to data source | Database connection failed |
| `SignalError` | Signal generation fails | Strategy execution error |
| `RiskError` | Risk validation fails | Position size exceeds limit |
| `RiskLimitExceededError` | Risk limit violated | Exposure limit exceeded |
| `ExecutionError` | Order execution fails | Order rejected by broker |
| `OrderRejectedError` | Broker rejects order | Invalid order parameters |
| `BrokerConnectionError` | Cannot connect to broker | API endpoint unreachable |
| `BrokerTimeoutError` | Broker request times out | API call exceeds timeout |

### Exception Best Practices

1. **Use Specific Exceptions**: Use the most specific exception type
   ```python
   # Good
   raise DataNotFoundError(f"Market not found: {market_id}")
   
   # Bad
   raise Exception("Market not found")
   ```

2. **Include Context**: Always include relevant context in error messages
   ```python
   # Good
   raise OrderRejectedError(
       f"Order rejected: {response.text}",
       order_id=order.id,
       market_id=order.market_id,
   )
   ```

3. **Preserve Original Exception**: Use `from` to preserve exception chain
   ```python
   try:
       response = client.get(url)
   except httpx.RequestError as e:
       raise BrokerConnectionError(f"Failed to connect: {e}") from e
   ```

4. **Log Before Raising**: Log errors with context before raising
   ```python
   logger.error("order_execution_failed", order_id=order.id, error=str(e))
   raise ExecutionError(f"Failed to execute order: {e}") from e
   ```

## Retry Logic

### Retry Pattern

**Location**: `src/polytrader/core/retry.py`

**Usage**:
```python
from polytrader.core.retry import retry_api_call

@retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
def get_markets(self) -> list[dict]:
    response = self.client.get("/events")
    if response.status_code != 200:
        raise DataError("Failed to fetch markets")
    return response.json()
```

### When to Retry

**Retry**:
- Network errors (connection refused, timeout)
- Transient API errors (5xx status codes)
- Rate limiting (429 status code)
- Database connection errors

**Don't Retry**:
- Authentication errors (401, 403)
- Validation errors (400 with clear error message)
- Not found errors (404)
- Business logic errors (order rejected)

### Retry Configuration

```python
@retry_api_call(
    max_attempts=3,        # Maximum retry attempts
    min_wait=1.0,          # Minimum wait between retries (seconds)
    max_wait=10.0,         # Maximum wait between retries (seconds)
    exponential_base=2.0,  # Exponential backoff base
)
```

## Circuit Breaker Pattern

### Circuit Breaker Usage

**Location**: `src/polytrader/core/circuit_breaker.py`

**Usage**:
```python
from polytrader.core.circuit_breaker import get_circuit_breaker, CircuitBreakerConfig

circuit_breaker = get_circuit_breaker(
    "clob_api",
    config=CircuitBreakerConfig(
        failure_threshold=5,      # Open after 5 failures
        timeout_seconds=30,        # Stay open for 30 seconds
        expected_exception=BrokerConnectionError,
    ),
)

try:
    result = circuit_breaker.call(lambda: clob_client.get_orderbook(...))
except CircuitBreakerOpenError:
    logger.warning("circuit_breaker_open", service="clob_api")
    # Fallback logic
```

### When to Use Circuit Breaker

**Use Circuit Breaker For**:
- External API calls (Polymarket APIs)
- Database operations
- Any operation that can fail and cause cascading failures

**Circuit Breaker States**:
- **Closed**: Normal operation, requests pass through
- **Open**: Too many failures, requests fail fast
- **Half-Open**: Testing if service recovered, allow limited requests

## Error Handling Patterns

### Pattern 1: Try-Except with Specific Handling

```python
try:
    order = execution_service.execute_order(order, market)
except OrderRejectedError as e:
    logger.warning("order_rejected", order_id=order.id, reason=str(e))
    # Handle rejection (maybe retry with different parameters)
except ExecutionError as e:
    logger.error("order_execution_failed", order_id=order.id, error=str(e))
    # Handle execution failure
except Exception as e:
    logger.error("unexpected_error", order_id=order.id, error=str(e), exc_info=True)
    raise
```

### Pattern 2: Validation Before Operation

```python
def execute_order(self, order: Order, market: Market) -> Order:
    # Validate before attempting execution
    if not order.market_id:
        raise ValidationError("Order missing market_id")
    if order.quantity <= 0:
        raise ValidationError("Order quantity must be positive")
    
    try:
        # Execute order
        return self._execute(order, market)
    except Exception as e:
        logger.error("execution_failed", order_id=order.id, error=str(e))
        raise ExecutionError(f"Failed to execute order: {e}") from e
```

### Pattern 3: Graceful Degradation

```python
def get_price(self, market_id: str, outcome_id: str) -> float:
    try:
        return self.clob_client.get_price(market_id, outcome_id)
    except BrokerConnectionError:
        logger.warning("clob_api_unavailable", falling_back_to_database=True)
        # Fallback to database
        with self.database.session() as session:
            outcome_repo = OutcomeRepository(session)
            outcome = outcome_repo.get(outcome_id)
            if outcome and outcome.price:
                return float(outcome.price)
        raise DataError("Price not available from API or database")
```

### Pattern 4: Batch Operations with Partial Success

```python
def bulk_create_orders(self, orders: list[Order]) -> list[Order]:
    successful = []
    failed = []
    
    for order in orders:
        try:
            executed = self.execute_order(order, market)
            successful.append(executed)
        except ExecutionError as e:
            logger.warning("order_failed", order_id=order.id, error=str(e))
            failed.append((order, e))
    
    if failed:
        logger.warning("bulk_operation_partial_failure", 
                      successful=len(successful), 
                      failed=len(failed))
    
    return successful
```

## Error Logging

### Logging Best Practices

1. **Always Log Errors**: Log before raising exceptions
   ```python
   logger.error("operation_failed", 
                operation="get_markets",
                error=str(e),
                exc_info=True)  # Include stack trace
   raise DataError(f"Failed to get markets: {e}") from e
   ```

2. **Include Context**: Add relevant context to logs
   ```python
   logger.error("order_execution_failed",
                order_id=order.id,
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                side=order.side.value,
                quantity=str(order.quantity),
                error=str(e))
   ```

3. **Use Appropriate Log Levels**:
   - **ERROR**: Operation failed, needs attention
   - **WARNING**: Recoverable issue, fallback used
   - **INFO**: Normal operation, important events
   - **DEBUG**: Detailed information for debugging

4. **Structured Logging**: Use key-value pairs
   ```python
   # Good
   logger.error("api_call_failed", 
                endpoint="/markets",
                status_code=500,
                response_time_ms=1234)
   
   # Bad
   logger.error(f"API call to /markets failed with status 500")
   ```

## Error Recovery Strategies

### Strategy 1: Retry with Exponential Backoff

```python
@retry_api_call(max_attempts=3, min_wait=1.0, max_wait=10.0)
def fetch_data(self):
    # Automatically retries with exponential backoff
    pass
```

### Strategy 2: Fallback to Alternative Source

```python
def get_market_data(self, market_id: str):
    try:
        return self.api_client.get_market(market_id)
    except DataConnectionError:
        # Fallback to database
        return self.database.get_market(market_id)
```

### Strategy 3: Use Cached Data

```python
def get_price(self, market_id: str, outcome_id: str) -> float:
    try:
        price = self.api_client.get_price(market_id, outcome_id)
        self.cache.set(f"price:{market_id}:{outcome_id}", price, ttl=60)
        return price
    except BrokerConnectionError:
        # Use cached data if available
        cached = self.cache.get(f"price:{market_id}:{outcome_id}")
        if cached:
            logger.warning("using_cached_price", market_id=market_id)
            return cached
        raise
```

### Strategy 4: Skip and Continue

```python
def process_markets(self, markets: list[Market]) -> list[Signal]:
    signals = []
    for market in markets:
        try:
            signal = self.generate_signal(market)
            if signal:
                signals.append(signal)
        except SignalError as e:
            logger.warning("signal_generation_failed", 
                          market_id=market.id, 
                          error=str(e))
            continue  # Skip this market, continue with others
    return signals
```

## Error Handling in Async Code

### Async Exception Handling

```python
async def fetch_multiple_markets(self, market_ids: list[str]) -> list[Market]:
    tasks = [self.fetch_market(mid) for mid in market_ids]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    markets = []
    errors = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error("market_fetch_failed", 
                        market_id=market_ids[i], 
                        error=str(result))
            errors.append((market_ids[i], result))
        else:
            markets.append(result)
    
    if errors:
        logger.warning("partial_fetch_failure", 
                      successful=len(markets), 
                      failed=len(errors))
    
    return markets
```

## Testing Error Handling

### Test Exception Scenarios

```python
def test_order_rejection():
    """Test handling of order rejection."""
    with pytest.raises(OrderRejectedError) as exc_info:
        execution_service.execute_order(invalid_order, market)
    
    assert "Order rejected" in str(exc_info.value)
    assert exc_info.value.order_id == invalid_order.id

def test_retry_logic():
    """Test retry on transient failures."""
    # Mock API to fail twice, then succeed
    mock_client.side_effect = [
        BrokerConnectionError("Connection refused"),
        BrokerConnectionError("Timeout"),
        {"markets": [...]}
    ]
    
    result = client.get_markets()
    assert len(result) > 0
    assert mock_client.call_count == 3
```

## Error Monitoring

### Metrics to Track

1. **Error Rates**: Count errors by type
2. **Error Latency**: Time to failure
3. **Recovery Time**: Time to recover from errors
4. **Circuit Breaker State**: Track circuit breaker open/close events

### Alerting

- **Critical Errors**: Alert immediately (execution failures, data corruption)
- **High Error Rate**: Alert if error rate > 5% over 5 minutes
- **Circuit Breaker Open**: Alert when circuit breaker opens
- **Recovery**: Alert when service recovers

---

*Last updated: 2025-01-16*
