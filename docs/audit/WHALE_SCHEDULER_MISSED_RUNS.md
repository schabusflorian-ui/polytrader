# Whale monitoring: "Run time of job was missed" — summary and fix

## Location

- **Service:** `WhaleMonitoringService`
- **File:** `src/polytrader/analytics/factors/whale_monitoring_service.py`
- **Scheduler:** `apscheduler.schedulers.asyncio.AsyncIOScheduler`

## How jobs are scheduled

| Job ID | Method | Trigger | Interval |
|--------|--------|---------|----------|
| `whale_tier1_hot` | `_monitor_tier1_hot` | interval | 2 min |
| `whale_tier2_warm` | `_monitor_tier2_warm` | interval | 5 min |
| `whale_tier3_cold` | `_monitor_tier3_cold` | interval | 15 min |
| `whale_trade_derivation` | `_derive_whale_trades` | interval | 5 min |
| `whale_tier_demotion` | `_check_tier_demotions` | interval | 15 min |
| `whale_snapshot_collection` | `_collect_whale_snapshots` | interval | 15 min |
| `whale_leaderboard_discovery` | `_discover_from_leaderboard` | interval | 6 h |
| `whale_lifecycle_check` | `_run_lifecycle_check` | cron | daily 00:00 UTC |
| `whale_profile_updates` | `_update_trader_profiles` | cron | daily 01:00 UTC |
| `whale_performance_history` | `_save_trader_performance_history` | cron | daily 02:00 UTC |

All job targets are **async** methods; the scheduler runs them in the asyncio event loop.

## Root cause of "Run time of job … was missed by …"

- **WhaleMonitoringService** instantiates `AsyncIOScheduler()` with **no** `job_defaults`.
- APScheduler then uses its default misfire behaviour: a very small grace window (effectively ~1 second). When the event loop is busy (other jobs, I/O, DB), a job can be dispatched slightly late; if the delay is &gt; 1s, APScheduler logs "Run time of job … was missed by …" (and may still run the job depending on version).
- **Contrast:** `FactorCalculationService` and `orchestration/scheduler.py` both set `job_defaults`: `misfire_grace_time` (60s / 30s), `coalesce=True`, `max_instances=1`. The shared `TaskScheduler` also suppresses APScheduler’s noisy "missed" logs by setting `apscheduler.*` loggers to ERROR.

So the whale service is the only one without grace time and coalesce; small, normal delays (~1s) therefore show up as "missed" warnings and log noise.

## What to do about it

1. **Add `job_defaults` to WhaleMonitoringService** (implemented):
   - `misfire_grace_time`: 60 seconds — jobs run every 2–15 min; 60s grace is enough for normal event-loop jitter.
   - `coalesce`: True — if several runs were missed, run once instead of piling up.
   - `max_instances`: 1 — prevent the same job from running concurrently.

2. **Optional:** Reduce log noise from APScheduler in the whale process (e.g. set `apscheduler.scheduler` / `apscheduler.executors.default` to ERROR in the script that starts the whale service), so only real errors are logged. This matches the approach in `orchestration/scheduler.py`.

3. **Optional:** Add a job-failure listener (as in `FactorCalculationService`) so job exceptions are logged explicitly and not swallowed by APScheduler.

---

**Status:** `job_defaults` added in `whale_monitoring_service.py`. Optional steps (2) and (3) can be done in a follow-up if desired.
