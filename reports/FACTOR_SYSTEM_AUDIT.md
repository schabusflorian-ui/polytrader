# Factor System Audit Report

**Date**: 2026-02-28
**Scope**: End-to-end audit of the factor calculation pipeline, data coverage, trading integration, and conceptual soundness.

---

## Executive Summary

The factor system is **not production-ready for live trading**. While the engineering infrastructure (computation pipeline, staleness circuit breakers, tiered scheduling) is well-built, the underlying data and methodology have critical gaps:

1. **The claimed momentum IC of 0.491 is invalid** — computed with look-ahead bias
2. **Only 2 of 22 stored factors show statistically meaningful signal** when tested correctly
3. **Composite score uses only 3 of 7 configured factors** — the code ignores 4 weights from config
4. **Only 50 of 34,000+ open markets have factor scores** (0.15% coverage)
5. **Factor scores are 7 days stale** (last computed 2026-02-21)
6. **Whale/smart-money factors are non-functional** — 52 snapshots across 192k markets (0.03% coverage)
7. **Momentum and volatility factors have no data** for historical IC validation

**Bottom line**: The system computes ~22 factors, but only ~7 have data coverage >90%, and of those, only `time_to_close_factor` (IC=-0.20) and `is_sports` (IC=+0.15) show real predictive signal.

---

## 1. Look-Ahead Bias in IC Calculation (CRITICAL)

### The Problem

The existing `FactorICAnalyzer` (`src/polytrader/backtest/factor_ic_analyzer.py:770-773`) computes factors at `reference_date=NOW` for all markets — including those that resolved months ago. This means:

- A market that resolved in November 2025 gets factors computed using February 2026 data
- Current liquidity, volume, and market state are correlated with historical outcomes
- The resulting IC=0.491 for momentum is an artifact of this contamination

### Evidence

Our lead-time validation (500 resolved markets, factors recomputed at T-7d through T-90d before resolution) shows:

| Factor | Claimed IC | Actual IC (T-30d) | p-value |
|--------|-----------|-------------------|---------|
| momentum_factor | +0.491 | **MISSING** (no OHLCV data) | N/A |
| liquidity_factor | -0.170 | -0.014 | 0.784 |
| volume_factor | +0.113 | -0.026 | 0.606 |
| time_to_close_factor | N/A | **-0.203** | 0.000006 |
| is_sports | N/A | **+0.154** | 0.0005 |
| market_age_factor | N/A | +0.079 | 0.078 |
| is_politics | N/A | +0.067 | 0.137 |
| is_crypto | N/A | -0.026 | 0.555 |

**Verdict**: CLEAN (no look-ahead bias in the factors we COULD test), but the two factors driving the composite score (momentum, liquidity) could not be independently validated because OHLCV bars don't exist near resolution dates for most markets.

### Impact

- The IC-validated weights in `config/factor_analysis.yaml` are based on biased ICs
- Momentum weight of 0.565 (dominates composite) is unjustified
- All category-specific overrides (crypto IC=0.67, NBA IC=0.65) are suspect

---

## 2. Data Coverage Gaps

### 2.1 Factor Score Coverage in DB

| Metric | Value |
|--------|-------|
| Total factor score rows | 52 |
| Unique markets with scores | 51 |
| Total open markets | 34,038 |
| Coverage | **0.15%** |
| Last computed | 2026-02-21 (7 days ago) |
| `market_age_factor` column | **MISSING** (migration not run) |

The factor calculation service is either not running or failing silently.

### 2.2 Per-Factor Data Availability

| Factor | Data Source | Coverage | Freshness | Status |
|--------|-----------|----------|-----------|--------|
| liquidity_factor | markets.liquidity | 100% | Live | OK |
| volume_factor | markets.volume_24h | 100% | Live | OK |
| time_to_close_factor | market.end_date | 100% | Static | OK |
| market_age_factor | market.start_date | 100% | Computed | **DB column missing** |
| is_politics/crypto/sports | market.category | 100% | Static | OK |
| momentum_factor | ohlcv_bars (30d lookback) | ~95% | Live | **No data near resolution dates** |
| volatility_factor | ohlcv_bars (30d lookback) | ~95% | Live | **No data near resolution dates** |
| smart_money_factor | whale_position_snapshots | **0.03%** | 7+ days | NON-FUNCTIONAL |
| whale_activity_factor | trader_profiles | **<1%** | 7 days | NON-FUNCTIONAL |
| sentiment_divergence | whale_position_snapshots | **0.03%** | 7+ days | NON-FUNCTIONAL |
| crowding_risk | whale_position_snapshots | **0.03%** | 7+ days | NON-FUNCTIONAL |
| smart_money_momentum | whale_position_snapshots | **0.03%** | 7+ days | NON-FUNCTIONAL |
| tier_performance | trader_profiles | **<1%** | 7 days | QUESTIONABLE |
| flow_imbalance | market_flow_metrics | Unknown | Unknown | UNVERIFIED |
| orderbook_pressure | orderbook_snapshots | **<1%** | Event-driven | SPARSE |
| manipulation_risk | quality_tracker | Unknown | Unknown | NOT IMPLEMENTED |
| quality_factor | resolution history | ~5% | Static | RESOLVED MARKETS ONLY |
| market_profitability | market_success_metrics | <5% | Batch | SELF-REFERENTIAL |

### 2.3 Unnormalized Factor Values in DB

From the 52 stored rows:

| Factor | Average | Expected Range | Issue |
|--------|---------|---------------|-------|
| momentum_factor | 5,040 | 0-100 | **Unnormalized** — raw percentage × 100 |
| volatility_factor | 1,790 | 0-100 | **Unnormalized** — raw annualized vol |
| smart_money_factor | 0.200 | 0-1 | Identical for all markets (no signal) |
| whale_activity_factor | 0.000 | 0-1 | Zero for all markets (no data) |

The `_normalize_factor()` method clamps to [-3, 3] then maps to [0, 1] — but momentum values of 5,000+ blow past the clamp, so the composite score is dominated entirely by momentum's extreme values.

---

## 3. Composite Score Issues

### 3.1 Code vs Config Mismatch

**Config** (`config/factor_analysis.yaml`) defines 7 factor weights:
```
momentum: 0.565, liquidity: 0.190, volume: 0.115,
time_to_close: 0.050, smart_money: 0.025, whale_activity: 0.025, market_age: 0.030
```

**Code** (`factor_calculator.py:2691-2694`) only uses 3:
```python
score = (
    weights.get('momentum', 0.635) * normalized_momentum +
    weights.get('liquidity', 0.220) * normalized_liquidity +
    weights.get('volume', 0.145) * normalized_volume
)
```

`time_to_close`, `smart_money`, `whale_activity`, and `market_age` are **silently ignored**.

### 3.2 Normalization Failure

Even the 3 factors used have broken normalization:
- momentum=5040 → clamp(-3,3) → 3.0 → map to [0,1] → 1.0 (always maxed out)
- This means composite score is effectively `0.635 * 1.0 + 0.220 * norm_liq + 0.145 * norm_vol`
- The 63.5% weight for momentum provides zero differentiation between markets

### 3.3 Percentile Columns

The `_percentile` columns (liquidity_percentile, volume_percentile, etc.) have perfect correlation (rho=1.0) with their base factors. They add no information but consume storage.

---

## 4. Trading Pipeline Integration

### 4.1 How Factors Enter Trading Decisions

```
FactorCalculationService (every 15-60 min)
    ↓ stores to market_factor_scores
MarketFilter.rank_markets() (reads composite_score)
    ↓ top markets by composite_score
SignalEngine._enrich_context() (loads factors, checks staleness)
    ↓ attaches to StrategyContext.factor_scores
Strategies (whale_following, information_flow, etc.)
    ↓ factor gates: whale_activity > 0.3, smart_money > 0.4
PositionSizer (Kelly * liquidity * quality)
    ↓ factor-adjusted position size
OrderMetadata (records factor_contributions for audit)
```

### 4.2 Staleness Circuit Breakers

| Layer | Threshold | Action |
|-------|-----------|--------|
| SignalEngine | 30 minutes | Nullifies all factors → factor-dependent strategies skip |
| MarketFilter | 2 hours | Warning log |
| MarketFilter | 6 hours | Hard reject — market excluded |

These thresholds are well-designed, but with factor scores 7 days old, **all factor-dependent strategies are permanently disabled**.

### 4.3 Strategies That Require Factors

| Strategy | Required Factor Gates | Status |
|----------|----------------------|--------|
| whale_following | whale_activity > 0.3, smart_money > 0.4, composite > 0.7 | **ALWAYS SKIPPED** (whale=0, smart_money=0.2) |
| information_flow | flow_imbalance > 0.2, momentum > 0.6 | **ALWAYS SKIPPED** (flow_imbalance missing) |
| Other strategies | No factor requirements | Continue without factors |

### 4.4 Market Filtering Impact

Markets without factor scores get `NEUTRAL_SCORE=50` (middle of 0-100). Since only 50 of 34,000 markets have scores, the market filter effectively does no differentiation — all markets look the same.

---

## 5. Conceptual Issues

### 5.1 IC Methodology Flaw

The `FactorICAnalyzer` correlates factors computed at time T_now with outcomes from time T_past. For IC to be valid, factors must be computed at time T_past (before the outcome was known). This is the textbook definition of look-ahead bias.

**Fix needed**: Store factor snapshots over time and correlate snapshot-at-T with outcome-at-T+N.

### 5.2 Self-Referential Profitability

`market_profitability_factor` uses OUR trading history, not market-wide profitability. This creates a feedback loop: we trade markets where we previously profited → we profit again (in-sample) → we increase the factor score → we trade more.

### 5.3 Time-to-Close Circularity for Resolved Markets

For resolved markets, `time_to_close_factor` uses `resolution_date` as the target, which is the outcome variable. The observed IC=-0.20 for `time_to_close_factor` may partially reflect this circularity (markets that resolved sooner had shorter time_to_close when computed on-demand).

### 5.4 No Factor Decay Modeling

Factors are treated as point-in-time snapshots with binary freshness (fresh or stale). There's no model for how quickly a factor's predictive power decays. A momentum reading from 29 minutes ago gets full weight; at 31 minutes it's discarded entirely.

### 5.5 Missing Factor Correlation Awareness

No mechanism detects or adjusts for factor correlation. The validation couldn't run the correlation test (no stored snapshots), but from the factor definitions, we'd expect:
- liquidity ↔ volume (highly correlated for Polymarket)
- momentum ↔ volatility (correlated for trending markets)
- smart_money ↔ whale_activity (same data source)

### 5.6 No Out-of-Sample Validation

All IC figures (both the biased originals and our corrected ones) are in-sample. No temporal cross-validation folds were computed because there are insufficient stored snapshots. We cannot measure whether factor predictiveness is stable over time.

---

## 6. What's Needed to Make Factors Useful in Trading

### P0 — Must Fix Before Any Factor Usage

| # | Issue | Fix | Effort |
|---|-------|-----|--------|
| 1 | **Factor calculation not running** | Restart FactorCalculationService, investigate why it stopped | 1 day |
| 2 | **market_age_factor DB column missing** | Run Alembic migration | 30 min |
| 3 | **Composite score ignores 4 factors** | Wire all 7 factors into `calculate_composite_score()` | 2 hours |
| 4 | **Momentum normalization broken** | Fix `_normalize_factor()` — momentum raw values (thousands) blow past [-3,3] clamp. Needs percentile-based normalization or proper z-scoring using historical distribution | 4 hours |
| 5 | **Recompute IC without look-ahead bias** | Fix `FactorICAnalyzer` to use stored snapshots, not on-demand computation at T_now | 1 day |

### P1 — Required for Factor-Driven Alpha

| # | Issue | Fix | Effort |
|---|-------|-----|--------|
| 6 | **Store factor snapshots continuously** | Ensure FactorCalculationService writes to `market_factor_scores` on schedule (every 15-60 min) for all active markets | 2 days |
| 7 | **Fix coverage to >80% of active markets** | Tier 1 (top 500 by volume) every 15 min, Tier 2 (all) every 60 min — as designed but not running | 1 day |
| 8 | **Recalibrate weights from clean IC** | After collecting 30+ days of stored snapshots, rerun IC analysis on resolved markets using T-30d snapshots | 2 days |
| 9 | **Remove self-referential profitability factor** | Replace `market_profitability_factor` with market-level metrics (e.g., historical category edge) | 1 day |
| 10 | **Drop whale-dependent factors or implement whale tracking** | Either disable smart_money/whale_activity/sentiment_divergence/crowding_risk OR implement continuous whale position tracking | 1 week |

### P2 — Required for Production Confidence

| # | Issue | Fix | Effort |
|---|-------|-----|--------|
| 11 | **Temporal cross-validation** | After 90+ days of snapshots, run quarterly fold CV to measure IC stability | 1 day |
| 12 | **Factor correlation monitoring** | Add pairwise Spearman check in factor computation; warn when |r|>0.7 | 2 days |
| 13 | **Factor decay modeling** | Replace binary fresh/stale with exponential decay weighting | 3 days |
| 14 | **OHLCV backfill for momentum validation** | Backfill historical OHLCV bars near resolution dates for the 192k resolved markets | 1 week |
| 15 | **Add factor contribution tracking dashboard** | Log and visualize which factors drove which trades and their PnL attribution | 1 week |

### P3 — Nice to Have

| # | Issue | Fix | Effort |
|---|-------|-----|--------|
| 16 | Remove unused Phase 4 microstructure stubs | Clean up referenced-but-unimplemented factors | 2 hours |
| 17 | Remove redundant percentile columns | Drop `_percentile` columns (rho=1.0 with base) | 1 hour |
| 18 | Add category-stratified IC monitoring | Per-category factor performance tracking | 3 days |

---

## 7. Recommended Immediate Action Plan

**Week 1**: Get the basics working
1. Run the `market_age_factor` migration
2. Fix `calculate_composite_score()` to use all 7 factors
3. Fix momentum normalization (z-score or percentile, not linear clamp)
4. Restart FactorCalculationService — investigate why it stopped
5. Verify factor scores are being written for active markets

**Week 2-3**: Establish clean IC baseline
6. Let factor scores accumulate for 2-3 weeks across all active markets
7. Disable whale-dependent factors (set weight=0) until whale tracking exists
8. Fix `FactorICAnalyzer` to use stored snapshots at T-30d before resolution

**Week 4**: Recalibrate
9. Recompute IC for all factors using stored snapshots
10. Recalibrate composite weights based on clean IC values
11. Re-enable factor-dependent strategies (whale_following, information_flow) only if underlying data exists

---

## 8. Current Factor Signal Strength (Honest Assessment)

Based on our bias-free validation (500 resolved markets, on-demand computation at T-30d):

| Factor | IC | Signal | Tradeable? |
|--------|-----|--------|-----------|
| time_to_close_factor | -0.203 | Markets closer to expiry are more predictable | **Yes** — but partially circular |
| is_sports | +0.154 | Sports markets resolve favorably more often | **Maybe** — may reflect market structure |
| market_age_factor | +0.079 | Older markets slightly more predictable | Weak — p=0.078 |
| is_politics | +0.067 | Not significant | No |
| volume_factor | -0.026 | Not significant | No |
| is_crypto | -0.026 | Not significant | No |
| liquidity_factor | -0.014 | Not significant | No |
| momentum_factor | ??? | **Could not test** — no OHLCV data | Unknown |
| volatility_factor | ??? | **Could not test** — no OHLCV data | Unknown |
| All whale factors | N/A | **No data** (0.03% coverage) | No |

**Honest take**: We currently have 1 factor with clear signal (time_to_close, IC=-0.20) and 1 that's suggestive (is_sports, IC=+0.15). The factor that dominates the composite (momentum, weight=0.565) cannot be validated. The entire whale intelligence layer is non-functional.
