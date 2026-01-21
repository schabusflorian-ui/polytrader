# Load Testing for Polytrader

Comprehensive load testing suite to validate system capacity and identify bottlenecks.

---

## Quick Start

```bash
# Install dependencies
pip install locust pytest-benchmark

# Run load tests
cd tests/load
locust -f load_test.py --host=http://localhost:8000

# Open web UI
open http://localhost:8089
```

---

## Test Scenarios

### 1. API Endpoint Load Test
- **Target**: API endpoints
- **Users**: 50-100 concurrent
- **Duration**: 10 minutes
- **Goal**: Validate API can handle expected load

### 2. Trading Loop Stress Test
- **Target**: Signal generation & trading
- **Markets**: 100-500
- **Duration**: 30 minutes
- **Goal**: Find maximum throughput

### 3. Database Load Test
- **Target**: Repository operations
- **Queries**: 1000-5000/sec
- **Duration**: 10 minutes
- **Goal**: Validate database pool sizing

### 4. Spike Test
- **Target**: Full system
- **Pattern**: Gradual increase then sudden spike
- **Duration**: 15 minutes
- **Goal**: Test system recovery

---

## Running Tests

### Basic Load Test

```bash
# Start with 10 users, spawn 1/sec, run for 5 minutes
locust -f load_test.py \
  --host=http://localhost:8000 \
  --users 10 \
  --spawn-rate 1 \
  --run-time 5m \
  --headless
```

### Stress Test (Find Limits)

```bash
# Gradually increase to 200 users
locust -f load_test.py \
  --host=http://localhost:8000 \
  --users 200 \
  --spawn-rate 10 \
  --run-time 30m \
  --headless
```

### Spike Test

```bash
# Sudden spike to 500 users
locust -f spike_test.py \
  --host=http://localhost:8000 \
  --users 500 \
  --spawn-rate 50 \
  --run-time 15m \
  --headless
```

---

## Expected Performance

### Phase 1 (Current - Single Instance)

| Metric | Target | Acceptable | Poor |
|--------|--------|------------|------|
| API Throughput | 100+ req/sec | 50-100 | <50 |
| Signal Generation | 10 markets/sec | 5-10 | <5 |
| Database Queries | 1000+ queries/sec | 500-1000 | <500 |
| P95 Latency | <100ms | 100-500ms | >500ms |
| Error Rate | <0.1% | 0.1-1% | >1% |
| Concurrent Users | 50+ | 20-50 | <20 |

### Phase 2 (Horizontal Scaling)

| Metric | Target | Notes |
|--------|--------|-------|
| API Throughput | 500+ req/sec | 3 instances |
| Signal Generation | 50 markets/sec | Distributed |
| Concurrent Users | 200+ | Load balanced |

---

## Monitoring During Load Tests

### Grafana Dashboard

Watch these panels during tests:
- System Status (should stay UP)
- DB Pool Utilization (should stay <90%)
- Error Rate (should stay <1%)
- Signal Generation Latency
- Memory Usage

### Prometheus Queries

```promql
# Request rate
rate(http_requests_total[1m])

# Error rate
rate(http_requests_total{status=~"5.."}[1m]) / rate(http_requests_total[1m])

# P95 latency
histogram_quantile(0.95, rate(http_request_duration_seconds_bucket[5m]))

# Database connections in use
polytrader_database_pool_utilization
```

---

## Test Results Analysis

### Collecting Results

```bash
# Run test with results export
locust -f load_test.py \
  --host=http://localhost:8000 \
  --users 100 \
  --spawn-rate 10 \
  --run-time 10m \
  --html results/load_test_$(date +%Y%m%d_%H%M%S).html \
  --csv results/load_test_$(date +%Y%m%d_%H%M%S)
```

### Analyzing Results

Look for:
1. **Response Time Distribution**
   - P50 < 50ms (good)
   - P95 < 100ms (good)
   - P99 < 500ms (acceptable)

2. **Throughput**
   - Requests/sec stable over time
   - No degradation under load

3. **Error Rate**
   - <0.1% is excellent
   - >1% indicates issues

4. **Resource Usage**
   - CPU <80% average
   - Memory stable (no leaks)
   - DB connections <90% pool

---

## Bottleneck Identification

### Common Bottlenecks

1. **Database Connection Pool**
   - **Symptom**: High latency, connection timeouts
   - **Fix**: Increase pool size
   - **Verify**: Check `polytrader_database_pool_utilization`

2. **ThreadPoolExecutor**
   - **Symptom**: Signal generation slow
   - **Fix**: Increase workers from 10 to 20
   - **Verify**: Check CPU utilization

3. **API Rate Limits**
   - **Symptom**: 429 errors from Polymarket
   - **Fix**: Increase cache TTL, reduce request frequency
   - **Verify**: Check rate limiter metrics

4. **Memory Pressure**
   - **Symptom**: GC pauses, OOM errors
   - **Fix**: Increase memory or reduce cache sizes
   - **Verify**: Run memory profiler

5. **GIL Contention (Python)**
   - **Symptom**: Poor CPU scaling
   - **Fix**: Use more async I/O, fewer CPU-heavy operations
   - **Verify**: Profile with py-spy

---

## Test Scenarios Detail

### Scenario 1: Normal Load
```bash
# Simulate typical production usage
locust -f load_test.py \
  --users 25 \
  --spawn-rate 2 \
  --run-time 30m
```

**Expected**:
- All requests succeed
- P95 latency <100ms
- No resource exhaustion

### Scenario 2: Peak Load
```bash
# Simulate peak trading hours
locust -f load_test.py \
  --users 100 \
  --spawn-rate 10 \
  --run-time 15m
```

**Expected**:
- >95% requests succeed
- P95 latency <500ms
- Resources stay within limits

### Scenario 3: Stress Test
```bash
# Find breaking point
locust -f load_test.py \
  --users 300 \
  --spawn-rate 20 \
  --run-time 10m
```

**Goal**: Find maximum capacity before degradation

### Scenario 4: Endurance Test
```bash
# Run for extended period
locust -f load_test.py \
  --users 50 \
  --spawn-rate 5 \
  --run-time 2h
```

**Goal**: Detect memory leaks, resource exhaustion

### Scenario 5: Spike Recovery
```bash
# Test recovery from sudden load
locust -f spike_test.py \
  --users 500 \
  --spawn-rate 100 \
  --run-time 5m
```

**Goal**: Verify system recovers gracefully

---

## Database Load Testing

### Test Repository Performance

```bash
# Run database-specific tests
pytest tests/load/test_database_load.py -v
```

### Expected Results

| Operation | Target Throughput | P95 Latency |
|-----------|------------------|-------------|
| Simple SELECT | 5000+ queries/sec | <5ms |
| JOIN queries | 1000+ queries/sec | <20ms |
| INSERT | 500+ inserts/sec | <10ms |
| Bulk INSERT | 5000+ rows/sec | <50ms |

---

## CI/CD Integration

### GitHub Actions

```yaml
name: Load Tests

on:
  schedule:
    - cron: '0 2 * * 0'  # Weekly on Sunday 2 AM
  workflow_dispatch:

jobs:
  load-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      
      - name: Setup Python
        uses: actions/setup-python@v2
        with:
          python-version: 3.11
      
      - name: Install dependencies
        run: |
          pip install locust pytest
      
      - name: Run load tests
        run: |
          locust -f tests/load/load_test.py \
            --host=https://staging.polytrader.com \
            --users 50 \
            --spawn-rate 5 \
            --run-time 10m \
            --headless \
            --html results/load_test.html \
            --csv results/load_test
      
      - name: Upload results
        uses: actions/upload-artifact@v2
        with:
          name: load-test-results
          path: results/
      
      - name: Check performance
        run: |
          python tests/load/check_performance.py results/load_test_stats.csv
```

---

## Troubleshooting

### High Response Times

```bash
# Check for slow endpoints
curl http://localhost:8000/api/metrics | grep duration | sort -t= -k2 -n

# Profile application
py-spy record -o profile.svg -- python -m polytrader.orchestration.trading_loop

# Check database slow queries
psql $DATABASE_URL -c "SELECT query, mean_exec_time FROM pg_stat_statements ORDER BY mean_exec_time DESC LIMIT 10;"
```

### High Error Rate

```bash
# Check error logs
tail -1000 logs/polytrader.log | grep ERROR

# Check circuit breaker status
curl http://localhost:8000/health/apis

# Check database connections
psql $DATABASE_URL -c "SELECT count(*) FROM pg_stat_activity WHERE datname='polytrader';"
```

### Memory Issues

```bash
# Run memory profiler
python scripts/profile_memory.py

# Check for leaks
# Run load test and watch memory grow
watch -n 1 'ps aux | grep python | grep polytrader'
```

---

## Reporting

### Generate Report

```bash
# After running tests
python tests/load/generate_report.py \
  --input results/load_test_stats.csv \
  --output reports/load_test_$(date +%Y%m%d).pdf
```

### Report Contents

1. **Executive Summary**
   - Test parameters
   - Pass/fail criteria
   - Overall results

2. **Performance Metrics**
   - Throughput (req/sec)
   - Response times (p50, p95, p99)
   - Error rate

3. **Resource Utilization**
   - CPU usage
   - Memory usage
   - Database connections
   - Network I/O

4. **Bottlenecks Identified**
   - Description
   - Impact
   - Recommended fixes

5. **Recommendations**
   - Scaling requirements
   - Configuration changes
   - Architecture improvements

---

## Files in this Directory

- `README.md` - This file
- `load_test.py` - Main load test scenarios
- `spike_test.py` - Spike testing scenarios
- `test_database_load.py` - Database-specific tests
- `check_performance.py` - Performance validation
- `generate_report.py` - Report generation
- `locust.conf` - Locust configuration

---

**Next**: Run your first load test!

```bash
cd tests/load
locust -f load_test.py --host=http://localhost:8000
```

Then open http://localhost:8089 and start the test.
