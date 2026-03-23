# Skip Metrics Dashboard Setup Guide

This guide explains how to set up and use the Skip Metrics Dashboard in Grafana.

---

## Dashboard Import

### Option 1: Automatic Import (if using Grafana provisioning)

1. Copy the dashboard JSON to your Grafana provisioning directory:
```bash
cp monitoring/grafana_skip_metrics_dashboard.json /etc/grafana/provisioning/dashboards/
```

2. Restart Grafana:
```bash
sudo systemctl restart grafana-server
```

The dashboard will appear automatically in Grafana under "Polytrader Skip Metrics Dashboard".

### Option 2: Manual Import via UI

1. Open Grafana in your browser
2. Click **+** → **Import** (left sidebar)
3. Click **Upload JSON file**
4. Select `monitoring/grafana_skip_metrics_dashboard.json`
5. Choose your Prometheus datasource
6. Click **Import**

The dashboard is now available at: `http://your-grafana-url/d/polytrader-skip-metrics`

---

## Dashboard Panels Overview

### 1. **Total Skips (Last Hour)** - Stat Panel
- **What**: Total number of skips across all components in the last hour
- **Use**: Quick health check - high numbers indicate issues
- **Alert Threshold**: Yellow >100, Red >500

### 2. **Skip Rate by Component** - Time Series
- **What**: Skip rate per minute for each component, broken down by reason
- **Use**: Identify which components are rejecting items and why
- **Action**: If one reason dominates, tune that threshold

### 3. **Top 10 Skip Reasons** - Pie Chart
- **What**: Most common skip reasons across all components (last 6h)
- **Use**: Quickly see what's blocking the most items
- **Example**: If "spread_too_wide" is 80%, increase `max_spread_pct`

### 4. **ExecutionValidator Rejections Breakdown** - Stacked Bars
- **What**: Breakdown of ExecutionValidator rejection reasons over time
- **Use**: Diagnose why trades aren't being placed
- **Common Reasons**:
  - `spread_too_wide` → Adjust `max_spread_pct` (default 10%)
  - `price_too_high` → Adjust `max_execution_price` (default 0.97)
  - `insufficient_net_edge` → Adjust `min_net_edge_pct` (default 1.5%)

### 5. **MarketFilter Rejections Breakdown** - Stacked Bars
- **What**: Breakdown of MarketFilter rejection reasons over time
- **Use**: See which filters are most active
- **Common Reasons**:
  - `hex_id` → Markets not yet canonicalized
  - `arbitrage_dominated` → Bot-heavy markets
  - `too_efficient` → Markets without edge

### 6. **Hex ID Canonicalization Progress** - Line Chart
- **What**: Rate of hex ID skips over time
- **Use**: Monitor canonicalization job progress
- **Expected**: Should trend DOWN as hex IDs are converted to numeric
- **Action**: If flat/increasing, check canonicalization service

### 7. **Skip Rate % by Component** - Gauge
- **What**: Percentage of items skipped vs processed per component
- **Use**: Health check for each component
- **Thresholds**:
  - Green: 0-50% (normal)
  - Yellow: 50-75% (check thresholds)
  - Orange: 75-90% (likely misconfigured)
  - Red: 90-100% (critical - component rejecting everything)

### 8. **Skip Activity Heatmap** - Heatmap
- **What**: Skip activity patterns by hour of day
- **Use**: Identify time-of-day trends (e.g., more skips during volatile hours)

### 9. **Skip Summary Table** - Table
- **What**: Sorted list of all skip reasons with counts (last hour)
- **Use**: Detailed breakdown for investigation
- **Sortable**: Click column headers to sort by component, reason, or count

---

## Alert Rules (Prometheus)

Add these alert rules to your Prometheus configuration:

```yaml
groups:
  - name: skip_metrics_alerts
    interval: 30s
    rules:
      # High skip rate alert
      - alert: HighSkipRate
        expr: |
          (sum by (component) (rate(polytrader_skips_total[5m])) /
          (sum by (component) (rate(polytrader_processed_total[5m])) +
           sum by (component) (rate(polytrader_skips_total[5m])))) > 0.8
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "High skip rate for {{ $labels.component }}"
          description: "{{ $labels.component }} is rejecting >80% of items (current: {{ $value | humanizePercentage }})"

      # ExecutionValidator rejection spike
      - alert: ExecutionValidatorRejectionSpike
        expr: |
          rate(polytrader_skips_total{component="execution_validator"}[5m]) * 60 > 10
        for: 2m
        labels:
          severity: warning
        annotations:
          summary: "ExecutionValidator rejection spike"
          description: "ExecutionValidator rejecting >10 signals/min (reason: {{ $labels.reason }})"

      # Canonicalization stalled
      - alert: CanonicalizationStalled
        expr: |
          increase(polytrader_skips_total{reason=~".*hex.*|.*condition_id.*"}[1h]) > 100
        for: 30m
        labels:
          severity: info
        annotations:
          summary: "Hex ID canonicalization may be stalled"
          description: "Still seeing {{ $value }} hex ID skips in the last hour"

      # Component rejecting everything
      - alert: ComponentRejectingEverything
        expr: |
          (sum by (component) (rate(polytrader_skips_total[10m])) /
          (sum by (component) (rate(polytrader_processed_total[10m])) +
           sum by (component) (rate(polytrader_skips_total[10m])))) > 0.95
        for: 5m
        labels:
          severity: critical
        annotations:
          summary: "{{ $labels.component }} rejecting >95% of items"
          description: "Component may be misconfigured or experiencing data quality issues"
```

Add to `/etc/prometheus/rules/skip_metrics.yml` and reload Prometheus:
```bash
sudo systemctl reload prometheus
```

---

## Common Troubleshooting Scenarios

### Scenario 1: No Trades Being Placed

**Dashboard Check**:
1. Open **ExecutionValidator Rejections Breakdown** panel
2. Check which reason dominates

**Common Fixes**:
- If `spread_too_wide` dominates:
  ```bash
  # Increase spread tolerance
  export EXECUTION_VALIDATOR_MAX_SPREAD_PCT=15.0  # Default: 10.0
  ```

- If `insufficient_net_edge` dominates:
  ```bash
  # Lower edge requirement
  export EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT=1.0  # Default: 1.5
  ```

### Scenario 2: High Hex ID Skip Rate

**Dashboard Check**:
1. Open **Hex ID Canonicalization Progress** panel
2. If line is flat/increasing, canonicalization is stalled

**Fix**:
```bash
# Run canonicalization script manually
python3 scripts/canonicalize_hex_markets.py

# Or check if canonicalization service is running
systemctl status polytrader-canonicalization
```

### Scenario 3: MarketFilter Rejecting Everything

**Dashboard Check**:
1. Open **MarketFilter Rejections Breakdown** panel
2. Check which filter is most active

**Common Fixes**:
- If `arbitrage_dominated` dominates → Normal (avoid bot-heavy markets)
- If `hex_id` dominates → Run canonicalization
- If `too_efficient` dominates → Lower efficiency threshold or disable filter

---

## Dashboard Customization

### Add New Panel

1. Click **Add panel** button (top right)
2. Choose panel type (Time series, Stat, etc.)
3. Add Prometheus query:
```promql
# Example: Top 5 rejection reasons
topk(5, sum by (reason) (increase(polytrader_skips_total[1h])))
```
4. Configure visualization
5. Click **Apply**

### Modify Time Range

- Default: Last 6 hours
- Click time range selector (top right) to change
- Recommended ranges:
  - Debugging: Last 1 hour
  - Trend analysis: Last 24 hours
  - Weekly review: Last 7 days

### Export Dashboard

1. Click **Share** (top right)
2. Click **Export**
3. Save JSON file
4. Commit to repository for version control

---

## Prometheus Query Examples

### Get total skips in last hour
```promql
sum(increase(polytrader_skips_total[1h]))
```

### Skip rate for ExecutionValidator
```promql
sum(rate(polytrader_skips_total{component="execution_validator"}[5m])) * 60
```

### Most common rejection reason
```promql
topk(1, sum by (reason) (increase(polytrader_skips_total[24h])))
```

### Canonicalization progress (daily trend)
```promql
sum(increase(polytrader_skips_total{reason=~".*hex.*"}[1d]))
```

### Skip rate percentage by component
```promql
(
  sum by (component) (rate(polytrader_skips_total[5m])) /
  (sum by (component) (rate(polytrader_processed_total[5m])) +
   sum by (component) (rate(polytrader_skips_total[5m])))
) * 100
```

---

## Next Steps

1. **Baseline Collection** (Week 1)
   - Monitor dashboard for 1 week
   - Document typical skip rates per component
   - Identify peak skip times

2. **Threshold Tuning** (Week 2)
   - Use data to adjust thresholds
   - Test changes in staging first
   - Monitor impact on dashboard

3. **Alert Setup** (Week 3)
   - Configure alerts based on baselines
   - Set up Slack/PagerDuty notifications
   - Test alert thresholds

4. **Documentation** (Ongoing)
   - Document normal vs abnormal skip rates
   - Add runbooks for common alerts
   - Update thresholds in config docs

---

## Support

- **Dashboard Issues**: Check Grafana logs at `/var/log/grafana/grafana.log`
- **Prometheus Queries**: Test in Prometheus UI first (`http://prometheus:9090`)
- **Metric Missing**: Verify Polytrader is exporting metrics at `/metrics` endpoint

For questions or issues, refer to:
- [SKIP_METRICS_VALIDATION_REPORT.md](SKIP_METRICS_VALIDATION_REPORT.md)
- [docs/SKIP_LISTS.md](../docs/SKIP_LISTS.md) (if it exists)
