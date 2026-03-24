# Strategy Optimization Status

Central tracking document for all strategies across the optimization pipeline.

**Last updated**: 2026-03-12 (parameter tuning for 6 rejected/not-run strategies)

**Pipeline**: `scripts/backtest/run_parameter_optimization.py`
**Reports**: `reports/optimization/<strategy_name>.json`
**Backtest window**: 60 days ending 2024-12-01, 200 max markets

---

## Campaign Summary

| Metric | Count |
|--------|-------|
| Total strategies registered | 43 |
| Tested through optimization | 12 |
| PROMOTE | 2 |
| PAPER_TRADE | 4 |
| REJECT | 4 |
| Pipeline ran but 0 trades | 2 |
| Not yet tested (OHLCV-only) | 9 |
| Not yet tested (needs special data) | 22 |

---

## Optimization Results (12 Tested)

### PROMOTE — Ready for canary/live deployment

| Strategy | Agent | Holdout Sharpe | Trades | Win Rate | PF | Overfit | Best Params |
|----------|-------|---------------|--------|----------|----|---------|-------------|
| `thorp_quantitative` | 09 | +2.22 | 1992 | 70.0% | 1.79 | 1.48 | kelly_fraction=0.35, max_strength=0.8, lookback_bars=10 |
| `mean_reversion_value_strategy` | 01 | +0.16 | 47 | 29.6% | 0.88 | 0.27 | mean_reversion_pct=0.9, min_edge_threshold=3.0, lookback_period=10 |

Notes:
- `thorp_quantitative`: Strong across the board. Category strengths: politics (pf=9.73), science (pf=2.26). Optimized params applied to code.
- `mean_reversion_value_strategy`: Promoted due to very low overfitting score (0.27), but marginal absolute performance. Low trade count (47) limits statistical confidence. Optimized params applied to code.

### PAPER_TRADE — Promising, needs paper validation

| Strategy | Agent | Holdout Sharpe | Trades | Win Rate | PF | Overfit | Best Params |
|----------|-------|---------------|--------|----------|----|---------|-------------|
| `systematic_risk_parity` | 09 | +3.32 | 1054 | 33.2% | 0.38 | 6.65 | (default params) |
| `regime_adaptive_systematic` | 09 | +1.49 | 2083 | 68.3% | 1.71 | 2.98 | high_vol_threshold=0.08, high_vol_confidence_scale=0.8 |
| `statistical_arbitrage` | 03 | +1.15 | 73 | 90.8% | 1.66 | 1.85 | (default params) |
| `value_based_market_selection` | 01 | +0.22 | 606 | 36.2% | 1.33 | 1.72 | min_edge_threshold=0.03, min_confidence=0.65 |

Notes:
- `systematic_risk_parity`: Highest holdout Sharpe but overfit score 6.65 is a red flag. Sub-1.0 profit factor suggests the Sharpe is driven by a few large wins.
- `regime_adaptive_systematic`: Good trade count and win rate. Overfit score 2.98 is above 1.5 threshold but not extreme.
- `statistical_arbitrage`: Excellent 90.8% win rate but only 73 trades — limited sample size.
- `value_based_market_selection`: Modest edge. Could benefit from longer validation window.

### REJECT — Not viable with original parameters (all re-tuned 2026-03-12)

| Strategy | Agent | Holdout Sharpe | Trades | Win Rate | PF | Reason | Tuning Applied |
|----------|-------|---------------|--------|----------|----|--------|----------------|
| `momentum_value_strategy` | 01 | -0.51 | 47 | 7.1% | 0.01 | Over-filtered | Relaxed consistency (0.6->0.45), strength (0.015->0.008), lookback (10->7), softened expiry penalty |
| `tail_risk_optionality` | 08 | -1.83 | 1040 | 25.6% | 0.43 | Politics killed it | Sports/entertainment/science only, shorter holds (60d->14d), tighter stop (-25%->-15%), lower TP (+100%->+50%) |
| `favorite_overpricing` | 08 | -2.19 | 288 | 25.2% | 0.36 | Edge was spread cost | Lower threshold (0.88->0.85), wider underdog range, faster exit (30d->14d), tighter stop (-15%->-10%), exclude crypto |
| `clear_win_detection` | 01 | -2.09 | 82 | 0.0% | 0.00 | Science destroyed it | Politics-only, wider margin (0.15->0.40), lower edge bar (0.05->0.03) |

### NOT_RUN — 0 baseline trades (re-tuned 2026-03-12)

| Strategy | Agent | Reason | Tuning Applied |
|----------|-------|--------|----------------|
| `time_decay_strategy` | 05 | 7-day entry window too narrow | Widened entry (7d->30d), lower signal threshold (0.6->0.4) |
| `time_decay_value_strategy` | 01 | 24h window + strict compound filters | Widened to 72h, relaxed stability (0.7->0.45), confidence (0.65->0.50), edge (0.05->0.03) |

---

## All Strategies by Agent

### Agent 01: Value Hunter (5 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `mean_reversion_value_strategy` | OHLCV | PROMOTE |
| `value_based_market_selection` | OHLCV | PAPER_TRADE |
| `momentum_value_strategy` | OHLCV | REJECT -> RE-TUNED |
| `clear_win_detection` | OHLCV | REJECT -> RE-TUNED (politics-only) |
| `time_decay_value_strategy` | OHLCV | NOT_RUN -> RE-TUNED (72h window) |

### Agent 02: Sentiment Trader (4 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `sentiment_divergence` | OHLCV + Whale/Sentiment | NOT_TESTED — needs sentiment data |
| `volatility_sentiment_strategy` | OHLCV + Sentiment | NOT_TESTED — needs sentiment data |
| `sentiment_mean_reversion_enhanced` | OHLCV + Sentiment | NOT_TESTED — needs sentiment data |
| `contrarian_strategy_enhanced` | OHLCV + Sentiment | NOT_TESTED — needs sentiment data |

### Agent 03: Arbitrage Specialist (5 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `statistical_arbitrage` | OHLCV + Cross-outcome | PAPER_TRADE |
| `correlation_arbitrage` | OHLCV + Cross-market | NOT_TESTED — needs cross-market data |
| `cross_platform_arbitrage` | OHLCV + External (Kalshi) | NOT_TESTED — needs Kalshi data |
| `triangular_arbitrage` | OHLCV + Cross-market cluster | NOT_TESTED — needs cross-market data |
| `sum_of_prob_arbitrage` | OHLCV + Cross-outcome | NOT_TESTED — could potentially test |

### Agent 04: Information Edge (5 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `information_asymmetry` | OHLCV + Whale data | NOT_TESTED — needs whale data |
| `information_flow` | OHLCV + Whale data | NOT_TESTED — needs whale data |
| `predictive_orderflow` | OHLCV + Orderbook + Whale | NOT_TESTED — needs orderbook + whale data |
| `enhanced_whale_following` | OHLCV + Whale quality | NOT_TESTED — needs whale data |
| `insider_signal` | OHLCV + Insider/Fresh wallet | NOT_TESTED — needs insider detection data |

### Agent 05: Timing Optimization (4 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `time_decay_strategy` | OHLCV | NOT_RUN -> RE-TUNED (30d window) |
| `temporal_pattern_strategy` | OHLCV | NOT_TESTED |
| `optimal_timing_strategy` | OHLCV | NOT_TESTED |
| `agent_05_enhanced` | OHLCV + Intelligence | NOT_TESTED — needs intelligence data |

### Agent 06: Market Maker (4 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `orderflow_strategy` | OHLCV + Orderbook | NOT_TESTED — needs orderbook data |
| `spread_capture_strategy` | OHLCV + Orderbook | NOT_TESTED — needs orderbook data |
| `liquidity_farming_strategy` | OHLCV + Orderbook | NOT_TESTED — needs orderbook data |
| `bonding_strategy` | OHLCV | NOT_TESTED |

### Agent 07: Market Efficiency (1 strategy)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `market_efficiency_strategy` | OHLCV + Intelligence | NOT_TESTED — needs intelligence data |

### Agent 08: Tail Risk / Universa (7 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `tail_risk_optionality` | OHLCV | REJECT -> RE-TUNED (sports/ent only, 14d hold) |
| `tail_risk_optionality_conservative` | OHLCV | NOT_TESTED |
| `tail_risk_taleb_style` | OHLCV | NOT_TESTED |
| `tail_risk_taleb_conservative` | OHLCV | NOT_TESTED |
| `tail_risk_vol_scaled` | OHLCV | NOT_TESTED |
| `favorite_overpricing` | OHLCV | REJECT -> RE-TUNED (no crypto, 14d hold) |
| `tail_risk_financed` | OHLCV | NOT_TESTED |

### Agent 09: Systematic Portfolio (3 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `thorp_quantitative` | OHLCV | PROMOTE |
| `regime_adaptive_systematic` | OHLCV | PAPER_TRADE |
| `systematic_risk_parity` | OHLCV | PAPER_TRADE |

### Agent 10: Technical Execution (1 strategy)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `technical_pattern` | OHLCV | NOT_TESTED |

### Agent 15: Microstructure (2 strategies)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `imbalance_reversion` | OHLCV + Orderbook | NOT_TESTED — needs orderbook data |
| `informed_flow_following` | OHLCV + Orderbook | NOT_TESTED — needs orderbook data |

### Agent 22: Competitive Intelligence (1 strategy)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `counter_strategy` | OHLCV + Intelligence (crowding) | NOT_TESTED — needs crowding data |

### Agent 23: Weather Forecast (1 strategy)

| Strategy | Data | Optimization Status |
|----------|------|-------------------|
| `weather_forecast_strategy` | OHLCV + External (NWP ensemble) | NOT_TESTED — needs NWP data |

---

## Untested OHLCV-Only Strategies (Batch 3 Candidates)

These strategies use only OHLCV data and can be tested through the optimization pipeline immediately:

| Strategy | Agent | Notes |
|----------|-------|-------|
| `temporal_pattern_strategy` | 05 | Time-of-day/day-of-week patterns |
| `optimal_timing_strategy` | 05 | Convergence models for entry/exit |
| `bonding_strategy` | 06 | Near-settlement high-probability plays |
| `tail_risk_optionality_conservative` | 08 | High-vol-only variant of rejected base strategy |
| `tail_risk_taleb_style` | 08 | NO stop-loss, convexity-based (different approach from rejected base) |
| `tail_risk_taleb_conservative` | 08 | Taleb-style with wide safety nets |
| `tail_risk_vol_scaled` | 08 | Vol-regime position scaling |
| `tail_risk_financed` | 08 | Combined tail + income (self-financing) |
| `technical_pattern` | 10 | MACD + Stochastic + DI |

Note: `time_decay_strategy` and `time_decay_value_strategy` are OHLCV-only but produced 0 trades — likely need a different backtest window with more near-resolution markets.

---

## Methodology

**Pipeline**: Baseline (default params, 60d) -> Sensitivity Analysis (perturbation per param) -> Grid Reduction (top 3 params) -> Grid Search (27 combos) -> Walk-Forward Validation (train 40d / test 20d) -> Report

**Recommendation criteria**:
- **PROMOTE**: Positive holdout Sharpe + overfit score < 1.5
- **PAPER_TRADE**: Positive holdout Sharpe but overfit score > 1.5 (or limited sample)
- **REJECT**: Negative holdout Sharpe or fundamentally broken

**Command**:
```bash
python scripts/backtest/run_parameter_optimization.py \
    --strategy <NAME> --validate --days 60 --end-date 2024-12-01 \
    --max-markets 200 --objective sharpe_ratio --train-days 40 --test-days 20
```
