# Agent 08: Universa Tail Risk — Handover Prompt

**You are taking over the Universa Tail Risk Agent (Agent 08).** This prompt gets you to code and context quickly.

---

## What You Own

- **Strategy:** Tail risk optionality — small bets on low-probability outcomes with large payoffs (Spitznagel/Taleb-style).
- **Registry name:** `tail_risk_optionality` (tags: `tail-risk`, `optionality`, `universa`, `agent08`).
- **Agent name in code:** `universa_tail_risk` (use this for backtests and walk-forward). Note: `agent_08` in scripts/config refers to **Time Decay**, not Universa.
- **Current implementation:** One strategy class; one registration path.

---

## Key Files

| Purpose | Path |
|--------|------|
| Strategy implementation | `src/polytrader/signals/polymarket/strategies/tail_risk_strategy.py` |
| Registration | `src/polytrader/signals/polymarket/strategies/auto_register.py` (Agent 8 block) |
| Volatility regime helper | `src/polytrader/signals/polymarket/strategies/volatility_regime_detector.py` |
| Risk / Kelly tail logic | `src/polytrader/risk/polymarket/tail_risk.py`, `.../kelly/tail_risk_manager.py` |
| Backtest wiring | `src/polytrader/backtest/tail_risk.py` |
| Unit tests | `tests/strategies/test_tail_risk_strategy.py` |
| Backtest tests | `tests/backtest/test_tail_risk.py` |
| Full agent spec | `PROMPTS/AGENTS/AGENT_08_universa_tail_risk.md` |
| Data requirements | `docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md` |

---

## Current Behavior (Summary)

- **Inputs:** `market`, `market_data`, `context`. Requires `market_data.all_outcomes`; uses `outcome.id` for signals (not `market.id`).
- **Ex-ante filters:** Min liquidity, min volume, time-to-close window; optional volatility regime (OHLCV) to allow/scale tail bets.
- **Signal rule:** Find outcome with price ≤ `tail_probability_threshold` (default 0.10). Require payoff multiplier 1/price ≥ `optionality_multiplier` (default 10x). Emit BUY on that outcome with strength from optionality (and optionally vol regime).
- **Risk controls:** Implemented in `get_risk_controls_for_signal()`: stop −25%, take-profit +100%, time exit (e.g. 60 days), no trailing stop.
- **Returns:** `StrategyResult.with_signals([signal], ...)` or `StrategyResult.no_signal(reason=..., strategy_name=self.name)`.

---

## Constraints (Do Not Break)

1. **Ex-ante only.** No resolution outcomes, future volatility, or “markets that worked well” in signal logic. See `docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md` and bias section in full spec.
2. **Risk controls.** Any new or modified strategy must implement `get_risk_controls_for_signal()` per `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` / `docs/STRATEGY_RISK_CONTROL_GUIDE.md`.
3. **Bias / competition.** Walk-forward, bias checks, min sample (e.g. 50 trades, 90 days), ex-ante filters only — as in `AGENT_08_universa_tail_risk.md`.

---

## Do First

1. **Read** `PROMPTS/AGENTS/AGENT_08_universa_tail_risk.md` (full spec, substrategies, competition rules).
2. **Read** `docs/TAIL_RISK_AGENT_DATA_REQUIREMENTS.md` (what data exists, what’s off-limits).
3. **Run** `pytest tests/strategies/test_tail_risk_strategy.py` and `tests/backtest/test_tail_risk.py` to confirm baseline.
4. **Optional:** Run paper trading with Agent 08 enabled and check “Signal generation health” for tail signals.

---

## Extending (Substrategies)

The full spec lists substrategies (Black Swan Capture, Anti-Fragility, Tail Hedging, Barbell, Volatility Exploitation). You can add new strategy classes and register them under Agent 08, or refine the single current strategy. Keep ex-ante data only and risk controls on every strategy that generates signals.
