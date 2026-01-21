# Alert Threshold Tuning Guide

How to fine-tune alert thresholds based on actual system behavior to minimize false positives while catching real issues.

---

## Overview

Alert thresholds should be tuned after collecting baseline metrics from your production system. This guide shows you how to:

1. Collect baseline metrics
2. Analyze system behavior
3. Calculate appropriate thresholds
4. Update alert rules
5. Monitor and iterate

---

## Baseline Collection Period

**Recommendation**: Run system for **7 days** before tuning alerts

**Why**:
- Captures weekly patterns
- Includes weekend vs weekday differences
- Shows peak vs off-peak behavior
- Reveals gradual trends

**During baseline period**:
- ✅ Run monitoring stack
- ✅ Collect all metrics
- ✅ Note any false positives
- ❌ Don't page on-call yet (use Slack only)

---

## Step-by-Step Tuning Process

### 1. Collect Baseline Metrics

```bash
# Export Prometheus data for analysis
curl 'http://localhost:9090/api/v1/query_range?query=polytrader_database_pool_utilization&start=2026-01-13T00:00:00Z&end=2026-01-20T00:00:00Z&step=60s' > baseline_pool_utilization.json

# Or use Grafana to visualize
open http://localhost:3000
```

### 2. Calculate Statistical Thresholds

For each metric, calculate:
- **Mean**: Average value
- **Std Dev**: Standard deviation
- **P95**: 95th percentile
- **P99**: 99th percentile
- **Max**: Maximum observed value

**Formula for threshold**:
```
Threshold = Mean + (N * Std Dev)

Where N = 2 for warning, N = 3 for critical
```

**Example**:
```
Database Pool Utilization:
  Mean: 0.45 (45%)
  Std Dev: 0.15
  P95: 0.72
  P99: 0.85
  Max: 0.92

Warning Threshold:  0.45 + (2 * 0.15) = 0.75 (75%)
Critical Threshold: 0.45 + (3 * 0.15) = 0.90 (90%)
```

### 3. Update Alert Rules

Edit `monitoring/prometheus_alerts.yml`:

```yaml
- alert: DatabaseConnectionPoolHigh
  expr: polytrader_database_pool_utilization > 0.75
  for: 10m
  labels:
    severity: warning
  annotations:
    summary: "Database pool utilization high"

- alert: DatabaseConnectionPoolExhausted
  expr: polytrader_database_pool_utilization > 0.90
  for: 5m
  labels:
    severity: critical
  annotations:
    summary: "Database pool nearly exhausted"
```

### 4. Reload Prometheus

```bash
# Reload config without restart
curl -X POST http://localhost:9090/-/reload

# Or restart
docker-compose restart prometheus
```

### 5. Monitor for False Positives

Track over next 7 days:
- How many alerts fired?
- Were they real issues?
- Were there issues without alerts?

---

## Tuning Individual Alerts

### Database Pool Utilization

**Default**: >0.9 for 5 minutes

**How to tune**:

1. Query current utilization:
```promql
histogram_quantile(0.95, 
  rate(polytrader_database_pool_utilization[7d])
)
```

2. Analyze pattern:
   - If P95 < 0.7: System is overprovisioned, threshold OK
   - If P95 > 0.8: System running hot, investigate or increase pool

3. Set threshold:
   - Warning: P95 + 0.05
   - Critical: P95 + 0.15

**Example tuning**:
```yaml
# Before: Generic threshold
expr: polytrader_database_pool_utilization > 0.9
for: 5m

# After: Tuned to your system
expr: polytrader_database_pool_utilization > 0.82
for: 10m  # Also increased duration to reduce noise
```

---

### Error Rate

**Default**: >10 errors/sec for 5 minutes

**How to tune**:

1. Calculate baseline error rate:
```promql
rate(polytrader_errors_total[7d])
```

2. Typical values:
   - Development: 0-1 errors/sec
   - Staging: 1-5 errors/sec
   - Production: 0.1-2 errors/sec

3. Set threshold:
   - Warning: Baseline * 5
   - Critical: Baseline * 10

**Example**:
```yaml
# Baseline: 0.5 errors/sec

# Warning at 2.5 errors/sec
- alert: HighErrorRate
  expr: rate(polytrader_errors_total[5m]) > 2.5
  for: 5m
  labels:
    severity: warning

# Critical at 5 errors/sec
- alert: CriticalErrorRate
  expr: rate(polytrader_errors_total[5m]) > 5
  for: 2m
  labels:
    severity: critical
```

---

### Latency Alerts

**Default**: P95 >100ms for database, >2s for signals

**How to tune**:

1. Query actual latencies:
```promql
histogram_quantile(0.95, 
  rate(polytrader_signal_generation_duration_seconds_bucket[7d])
)
```

2. Calculate thresholds:
   - Warning: P95 * 1.5
   - Critical: P95 * 2.0

3. Consider business requirements:
   - Can users tolerate 200ms?
   - Will 3s signals miss opportunities?

**Example**:
```yaml
# Observed P95: 0.8s

# Warning at 1.2s (1.5x)
- alert: HighSignalLatency
  expr: histogram_quantile(0.95, rate(polytrader_signal_generation_duration_seconds_bucket[5m])) > 1.2
  for: 10m
  labels:
    severity: warning

# Critical at 1.6s (2x)
- alert: CriticalSignalLatency
  expr: histogram_quantile(0.95, rate(polytrader_signal_generation_duration_seconds_bucket[5m])) > 1.6
  for: 5m
  labels:
    severity: critical
```

---

### Memory Usage

**Default**: >3.5GB for 10 minutes

**How to tune**:

1. Track memory growth:
```promql
process_resident_memory_bytes / 1024 / 1024 / 1024
```

2. Check for leaks:
   - Steady: Good
   - Gradual increase: Possible leak
   - Sawtooth pattern: GC working correctly

3. Set threshold:
   - Warning: 80% of available RAM
   - Critical: 90% of available RAM

**Example with 4GB RAM**:
```yaml
# Warning at 3.2GB (80%)
- alert: HighMemoryUsage
  expr: process_resident_memory_bytes{job="polytrader"} / 1024 / 1024 / 1024 > 3.2
  for: 15m
  labels:
    severity: warning

# Critical at 3.6GB (90%)
- alert: CriticalMemoryUsage
  expr: process_resident_memory_bytes{job="polytrader"} / 1024 / 1024 / 1024 > 3.6
  for: 5m
  labels:
    severity: critical
```

---

### Agent Performance Alerts

**Default**: IC <0.05 for 24 hours

**How to tune**:

1. Track agent IC scores:
```promql
polytrader_agent_ic_score
```

2. Understand acceptable range:
   - Great: IC > 0.10
   - Good: IC > 0.05
   - Acceptable: IC > 0.02
   - Poor: IC < 0.02

3. Set threshold based on strategy:
   - High-frequency: Lower IC acceptable
   - Low-frequency: Higher IC expected

**Example**:
```yaml
# For momentum strategy (expects higher IC)
- alert: MomentumAgentLowIC
  expr: polytrader_agent_ic_score{agent_name="momentum"} < 0.08
  for: 48h
  labels:
    severity: warning

# For mean-reversion (lower IC acceptable)
- alert: MeanReversionAgentLowIC
  expr: polytrader_agent_ic_score{agent_name="mean_reversion"} < 0.03
  for: 48h
  labels:
    severity: warning
```

---

### Business Metrics

**Default**: No orders for 2 hours

**How to tune**:

1. Understand trading frequency:
```promql
rate(polytrader_orders_placed_total[24h])
```

2. Calculate expected rate:
   - High frequency: 10+ orders/hour
   - Medium frequency: 1-10 orders/hour
   - Low frequency: <1 order/hour

3. Set alert based on expected:
   - No orders for 2x normal interval

**Example**:
```yaml
# Normal: 5 orders/hour (12 minute intervals)
# Alert if no orders for 24 minutes (2x)

- alert: NoRecentOrders
  expr: rate(polytrader_orders_placed_total[30m]) == 0
  for: 30m
  labels:
    severity: warning
  annotations:
    summary: "No orders placed in 30 minutes"
```

---

## Advanced Tuning Techniques

### 1. Time-Based Thresholds

Different thresholds for different times:

```yaml
# Higher threshold during trading hours
- alert: HighLatencyTradingHours
  expr: |
    histogram_quantile(0.95, rate(polytrader_signal_generation_duration_seconds_bucket[5m])) > 0.5
    AND
    hour() >= 9 AND hour() <= 17
  for: 5m

# Lower threshold outside trading hours
- alert: HighLatencyOffHours
  expr: |
    histogram_quantile(0.95, rate(polytrader_signal_generation_duration_seconds_bucket[5m])) > 2.0
    AND
    (hour() < 9 OR hour() > 17)
  for: 10m
```

### 2. Adaptive Thresholds

Use moving averages:

```yaml
# Alert if current value is 2x the 1-hour average
- alert: SuddenErrorSpike
  expr: |
    rate(polytrader_errors_total[5m])
    >
    2 * avg_over_time(rate(polytrader_errors_total[5m])[1h:5m])
  for: 5m
```

### 3. Composite Alerts

Multiple conditions:

```yaml
# Alert only if both high latency AND high error rate
- alert: SystemDegraded
  expr: |
    (
      histogram_quantile(0.95, rate(polytrader_signal_generation_duration_seconds_bucket[5m])) > 1.0
      AND
      rate(polytrader_errors_total[5m]) > 1.0
    )
  for: 5m
  labels:
    severity: critical
```

### 4. Rate of Change Alerts

Alert on sudden changes:

```yaml
# Alert if pool utilization increases by >20% in 5 minutes
- alert: RapidPoolGrowth
  expr: |
    (
      polytrader_database_pool_utilization
      -
      polytrader_database_pool_utilization offset 5m
    ) > 0.2
  labels:
    severity: warning
```

---

## Tuning Checklist

For each alert, verify:

- [ ] Threshold is based on actual metrics (not guesses)
- [ ] `for:` duration reduces false positives
- [ ] Alert fired in test scenarios
- [ ] Alert didn't fire for normal behavior
- [ ] Action in annotation is clear
- [ ] Severity is appropriate
- [ ] Tested with actual data

---

## Common Mistakes

### 1. Thresholds Too Sensitive

**Problem**: Alerts fire constantly for normal variance

**Solution**: 
- Increase threshold
- Increase `for:` duration
- Use P95 instead of max values

**Example**:
```yaml
# Too sensitive
expr: polytrader_database_pool_utilization > 0.5
for: 1m

# Better
expr: polytrader_database_pool_utilization > 0.8
for: 10m
```

### 2. Thresholds Too Lenient

**Problem**: Real issues don't trigger alerts

**Solution**:
- Decrease threshold
- Decrease `for:` duration
- Add multiple severity levels

**Example**:
```yaml
# Too lenient
expr: rate(polytrader_errors_total[5m]) > 100
for: 30m

# Better - two levels
# Warning
expr: rate(polytrader_errors_total[5m]) > 5
for: 5m

# Critical
expr: rate(polytrader_errors_total[5m]) > 20
for: 2m
```

### 3. Missing Context

**Problem**: Alert fires but unclear what to do

**Solution**: Add detailed annotations

```yaml
# Bad
annotations:
  summary: "High latency"

# Good
annotations:
  summary: "Signal generation P95 latency is {{ $value }}s (threshold: 2s)"
  description: "Latency has been above threshold for {{ $labels.instance }}"
  action: |
    1. Check Grafana dashboard
    2. Review strategy performance
    3. Consider increasing ThreadPoolExecutor workers
    4. Check for slow database queries
```

### 4. Alert Fatigue

**Problem**: Too many alerts, team ignores them

**Solution**:
- Group related alerts
- Increase thresholds
- Use inhibition rules
- Implement alert escalation

```yaml
# Group alerts by component
route:
  group_by: ['component', 'severity']
  group_wait: 30s
  group_interval: 5m

# Suppress warnings when critical firing
inhibit_rules:
  - source_match:
      severity: critical
    target_match:
      severity: warning
    equal: ['component']
```

---

## Monitoring Alert Effectiveness

### Track These Metrics

1. **False Positive Rate**
   - Target: <5%
   - Track alerts that fired but weren't real issues

2. **True Positive Rate**
   - Target: >95%
   - Track real issues that triggered alerts

3. **Time to Detection**
   - Target: <5 minutes
   - Time from issue start to alert

4. **Time to Resolution**
   - Target: <30 minutes for critical
   - Time from alert to issue resolved

### Monthly Review Process

1. Export alert history:
```bash
# Get alerts from last 30 days
curl 'http://localhost:9090/api/v1/query?query=ALERTS{alertstate="firing"}' > alerts_history.json
```

2. Analyze:
   - Which alerts fired most?
   - Were they actionable?
   - Were any false positives?
   - Did we miss any real issues?

3. Adjust:
   - Tune thresholds
   - Add missing alerts
   - Remove noisy alerts
   - Update documentation

---

## Tuning Tools

### Prometheus Query Examples

```bash
# Calculate baseline statistics
curl 'http://localhost:9090/api/v1/query' \
  --data-urlencode 'query=quantile(0.95, polytrader_database_pool_utilization)'

# Get histogram
curl 'http://localhost:9090/api/v1/query_range' \
  --data-urlencode 'query=histogram_quantile(0.95, rate(polytrader_signal_generation_duration_seconds_bucket[1h]))' \
  --data-urlencode 'start=2026-01-13T00:00:00Z' \
  --data-urlencode 'end=2026-01-20T00:00:00Z' \
  --data-urlencode 'step=3600'
```

### Python Analysis Script

```python
import json
import statistics

# Load exported metrics
with open('baseline_metrics.json') as f:
    data = json.load(f)

values = [float(v[1]) for v in data['data']['result'][0]['values']]

# Calculate statistics
mean = statistics.mean(values)
stdev = statistics.stdev(values)
p95 = statistics.quantiles(values, n=20)[18]  # 95th percentile
max_val = max(values)

# Calculate thresholds
warning_threshold = mean + (2 * stdev)
critical_threshold = mean + (3 * stdev)

print(f"Mean: {mean:.2f}")
print(f"Std Dev: {stdev:.2f}")
print(f"P95: {p95:.2f}")
print(f"Max: {max_val:.2f}")
print(f"\nRecommended Thresholds:")
print(f"Warning: {warning_threshold:.2f}")
print(f"Critical: {critical_threshold:.2f}")
```

---

## Template for New Alerts

When adding new alerts, use this template:

```yaml
# Alert Name: <Descriptive name>
# Purpose: <Why this alert exists>
# Baseline: <What metrics showed during baseline collection>
# Threshold Calculation: <How threshold was determined>

- alert: NewAlert
  expr: metric_name > threshold
  for: 5m  # <Duration to reduce false positives>
  labels:
    severity: warning  # or critical
    component: database  # System component
  annotations:
    summary: "<Brief description with value: {{ $value }}>"
    description: |
      <Detailed description>
      Current value: {{ $value }}
      Threshold: <threshold>
      Duration: {{ $labels.for }}
    action: |
      1. <First troubleshooting step>
      2. <Second troubleshooting step>
      3. <Escalation path if unresolved>
```

---

## Success Metrics

After tuning, you should see:

✅ **Fewer false positives** (<5% of alerts)  
✅ **Faster incident detection** (<5 min MTTD)  
✅ **Clear actionable alerts** (team knows what to do)  
✅ **Appropriate severity** (critical = page, warning = ticket)  
✅ **No alert fatigue** (team trusts alerts)

---

## Summary

1. **Collect baseline**: Run for 7 days
2. **Calculate thresholds**: Mean + (2-3 × Std Dev)
3. **Update alerts**: Edit prometheus_alerts.yml
4. **Test thoroughly**: Verify with actual data
5. **Monitor effectiveness**: Track false positives
6. **Iterate monthly**: Continuous improvement

**Time investment**: 
- Initial setup: 2-4 hours
- Monthly review: 30 minutes
- ROI: Massive (fewer pages, faster resolution)

---

**Remember**: Perfect is the enemy of good. Start with reasonable thresholds and iterate based on real data.
