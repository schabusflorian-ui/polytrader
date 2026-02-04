# Paper trading – which script to run (from docs)

## Recommended for signal-generation validation (all agents, real markets)

**Script:** `scripts/core/deploy/deploy_all_agents_paper_trading.py`

**Docs:**  
- [SIGNAL_GENERATION_THRESHOLDS_AND_FILTERS.md](SIGNAL_GENERATION_THRESHOLDS_AND_FILTERS.md)  
- [SIGNAL_GENERATION_TROUBLESHOOTING.md](SIGNAL_GENERATION_TROUBLESHOOTING.md)

**Command (from docs):**
```bash
python3 scripts/core/deploy/deploy_all_agents_paper_trading.py --debug-signals --duration-minutes 15 --cycle-interval 5 2>&1 | tee paper_trading_validate.log
```

- Prints **Signal generation health** each cycle (markets with/without outcomes, strategy calls, with signals / empty / None).  
- With `--debug-signals`: logs per-call `rejection_reason` for empty results.

---

## Other paper-trading entry points

| Script | Use case |
|--------|----------|
| `deployment/paper_trading.py` | HRP paper simulator; uses **mock** prices (`market_0`…`market_9`). Runs full TradePlanner → HRP path. |
| `deployment/deploy.py --phase paper` | Week 2 deployment; also uses mock prices, runs HRP paper simulator. |
| `scripts/core/run/run_paper_trading.py` | **Microstructure** signals only (MicrostructureSignalGenerator), not the all-agents strategy registry. |

So for “all agents, real markets, signal health + rejection reasons,” use **deploy_all_agents_paper_trading.py** as above.

---

## Run note

- One **full cycle** (all strategies × all markets) takes **~7+ minutes**. The **Signal generation health** block is printed only at the **end of each cycle**.
- To see the health block, run at least **10–15 minutes** (e.g. `--duration-minutes 15 --cycle-interval 5`) or let one cycle complete.
- Log from last run: **`paper_trading_validate.log`** (project root; written when using `2>&1 | tee paper_trading_validate.log`).
