# Tail Risk Strategy Variants — Paper Trading Guide

**Goal:** Compare different approaches to Universa-style tail risk in prediction markets.  
**Problem:** Pure tail-buying bleeds premium; Universa finances tails with income.  
**Solution:** Test variants that reduce bleed (vol scaling) or add income (short favorites).

---

## Available Variants

| Strategy Name | Description | Financing Approach |
|---------------|-------------|--------------------|
| `tail_risk_optionality` | **Baseline.** Long tail only. | None (bleeds) |
| `tail_risk_optionality_conservative` | Tail only in high-vol regime. | Reduces bleed by skipping calm |
| `tail_risk_vol_scaled` | Tail with vol-based sizing (0.5x calm, 1.5x stress). | Reduces bleed, concentrates |
| `favorite_overpricing` | Income leg only: buy underdog when favorite > 88¢. | Generates income |
| `tail_risk_financed` | **Combined:** tail + financing in one strategy. | Self-financing |

---

## How Each Works

### 1. `tail_risk_optionality` (baseline)

- **Signals:** LONG low-price outcomes (≤10¢) with ≥10x payoff.
- **Risk controls:** -25% stop, +100% TP, resolution-aware time exit.
- **Bleed:** High — pays premium on all tails, loses on most.
- **Wins:** Rare large wins when tail hits.

### 2. `tail_risk_optionality_conservative`

- Same as baseline, but **only signals in HIGH_VOL or CRISIS regime**.
- **Bleed:** Lower — skips calm periods where tails may be fairly priced.
- **Trade-off:** Fewer trades; may miss tails that happen in calm.

### 3. `tail_risk_vol_scaled`

- Signals on all tails, but **scales strength by vol regime**:
  - LOW_VOL: strength × 0.25
  - NORMAL: strength × 0.5
  - HIGH_VOL / CRISIS: strength × 1.5
- **Bleed:** Reduced in calm (smaller positions), concentrated in stress.
- **Advantage:** Doesn't skip trades entirely; just sizes smaller.

### 4. `favorite_overpricing` (income leg)

- **Signals:** LONG underdog when favorite is > 88¢ and underdog is 5–20¢.
- **Idea:** Favorite-longshot bias or retail flow may overprice favorites; underdog is underpriced.
- **Risk controls:** -15% stop, +50% TP, 30-day max hold.
- **P&L profile:** Frequent small wins (underdog wins), rare large losses (favorite actually wins).
- **Use:** Run alongside tail strategies as income/financing leg.

### 5. `tail_risk_financed` (combined)

- **Signals:**
  1. If tail conditions met (≤10¢, ≥10x payoff): emit tail signal.
  2. Else if favorite > 88¢ and underdog in range: emit financing signal.
- **Risk controls:** Tail profile for tail signals, income profile for financing signals.
- **Idea:** Same strategy emits both tail and financing; closer to Universa's self-financing structure.

---

## Paper Trading Comparison

### Step 1: Enable strategies

All variants are auto-registered. Verify:

```bash
python3 -c "from polytrader.signals.polymarket.strategies.auto_register import get_default_registry; r = get_default_registry(); print([s for s in r.list_all() if 'tail' in s.lower() or 'favorite' in s.lower()])"
```

Expected output:
```
['tail_risk_optionality', 'tail_risk_optionality_conservative', 'tail_risk_vol_scaled', 'favorite_overpricing', 'tail_risk_financed']
```

### Step 2: Run paper trading

Option A: **Single strategy per agent** (easiest to compare)

```bash
# Start paper trading for each variant
python scripts/paper_trading/run_paper_trading.py --strategy tail_risk_optionality
python scripts/paper_trading/run_paper_trading.py --strategy tail_risk_vol_scaled
python scripts/paper_trading/run_paper_trading.py --strategy tail_risk_financed
```

Option B: **Multi-strategy barbell** (simulate portfolio)

```bash
# Run baseline + income leg together
python scripts/paper_trading/run_paper_trading.py --strategies tail_risk_optionality,favorite_overpricing
```

### Step 3: Compare metrics

After N days (suggest 30–90 days), compare:

| Metric | Baseline | Conservative | Vol-Scaled | Financed | Barbell |
|--------|----------|--------------|------------|----------|---------|
| Total trades | | | | | |
| Win rate | | | | | |
| Sharpe ratio | | | | | |
| Max drawdown | | | | | |
| Bleed rate (avg daily loss when no win) | | | | | |
| Tail hit rate | | | | | |

**Key questions:**
1. Does vol scaling reduce bleed without hurting tail capture?
2. Does the financing leg generate net income?
3. Does the combined/barbell improve Sharpe vs baseline?

---

## Expected Results (Hypotheses)

| Variant | Expected Sharpe | Expected DD | Notes |
|---------|-----------------|-------------|-------|
| Baseline | Low (~0.3) | High | Bleeds in calm |
| Conservative | Medium (~0.5) | Medium | Fewer trades, misses some tails |
| Vol-Scaled | Medium-High (~0.6) | Medium | Best balance? |
| Financed | High (~0.7) | Medium-Low | If edge on both legs |
| Barbell | High (~0.7) | Low | Multi-strategy diversification |

---

## Configuration Tuning

You can adjust parameters in `auto_register.py` or pass custom config:

```python
from polytrader.signals.polymarket.strategies.tail_risk_variants import TailRiskVolScaledStrategy

# Custom vol scaling
strategy = TailRiskVolScaledStrategy(
    low_vol_scale=0.3,   # Even smaller in calm
    high_vol_scale=2.0,  # Even larger in stress
)
```

### Key parameters to tune

| Parameter | Default | What it controls |
|-----------|---------|------------------|
| `low_vol_scale` | 0.5 | Position size multiplier in calm |
| `high_vol_scale` | 1.5 | Position size multiplier in stress |
| `favorite_overpricing_threshold` | 0.88 | Min favorite price to trigger financing |
| `min_underdog_price` | 0.05 | Min underdog price (avoid illiquid) |
| `max_underdog_price` | 0.20 | Max underdog price (keep optionality) |

---

## Next Steps After Paper Trading

1. **If vol-scaled wins:** Make it the default, deprecate baseline.
2. **If financed wins:** Investigate why; may need separate capital allocation for each leg.
3. **If barbell wins:** Recommend running tail + income agents together at portfolio level.
4. **If nothing beats baseline:** Investigate whether Polymarket favorites are not actually overpriced (no financing edge).

---

## References

- Strategy code: `src/polytrader/signals/polymarket/strategies/tail_risk_variants.py`
- Baseline: `src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py`
- Implementation plan: `docs/UNIVERSA_TAIL_RISK_IMPLEMENTATION_PLAN.md`
- Expert audit: `docs/UNIVERSA_TAIL_RISK_EXPERT_AUDIT_REPORT.md`
