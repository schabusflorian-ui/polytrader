# Railway Deployment & Diagnostics Template
> Deploy, diagnose, or manage Railway services without common misconfigurations.

## Pre-Load These Files

1. `docs/ref/SERVICES.md` -- canonical service names, RAM, health checks, start commands
2. `docs/ref/RAILWAY_QUICK_REF.md` -- CLI commands, emergency stop, resume sequence
3. `docs/ref/GOTCHAS.md` -- read G-020 through G-026 (Railway traps)
4. `railway.toml` -- source of truth for all service configuration

## Service Name Lookup

| Wrong Name (from old docs) | Correct Railway Name |
|---------------------------|---------------------|
| `trading-loop` | `paper-trading` |
| `analytics` | does not exist |
| `whales` | `polytrader-whales` |
| `intelligence` | `polytrader-intelligence` |
| `factors` | `polytrader-factors` |

**Health checks:** Only `api` (`/health/live`) and `data-collection` (`:8001/health/live`) have HTTP endpoints. All other services are workers -- do NOT curl them.

## Gotchas for This Task

- **G-020**: LOG_LEVEL=WARNING default. 500 log/sec limit. Use INFO only for short debug sessions.
- **G-021**: Storage is ephemeral. Never persist state to filesystem.
- **G-022**: Push to main = auto-deploy (except `backtest` which has no watchPatterns).
- **G-023**: Service names in old docs are WRONG. Always verify against `railway.toml`.
- **G-024**: Only `api` + `data-collection` have HTTP health checks. Workers have NONE.
- **G-025**: DB proxy timeout = 5 min. Pool recycle = 280s. Connection resets = this.
- **G-026**: 3 restart retries max, then service stays down. Needs manual redeploy.

## Decision Gates

| ASK before proceeding | EXECUTE autonomously |
|-----------------------|---------------------|
| Scaling services up or down | Viewing logs, checking status |
| Changing env vars in production | Verifying health checks |
| Deploying new services | Reading configs |
| Running or clearing kill switch | Diagnosing errors from logs |

## Workflow: Deploy

1. **Verify** service name against `railway.toml` (not from memory or old docs).
2. **Check** current status: `railway status`.
3. **Review** required env vars from `docs/ref/SERVICES.md`.
4. **Deploy**: push to main (auto-deploy) or manual redeploy via dashboard.
5. **Monitor**: `railway logs --service [name] --since 5m`.
6. **Verify**: health check (HTTP services) or log output (workers).

## Workflow: Diagnose

1. **Identify** correct service name (see lookup table above).
2. **Check** if running: `railway status`.
3. **Read** recent logs: `railway logs --service [name] --since 1h`.
4. **Filter** for errors: pipe through `grep ERROR`.
5. **Check** restart count -- after 3 failures, service stays down (G-026).
6. **Check** DB connectivity -- look for `Connection reset` (G-025: 280s pool recycle).
7. **Check** LOG_LEVEL -- if set to WARNING, INFO logs are invisible (G-020).

## Verification Checklist

- [ ] Service name matches `railway.toml` exactly
- [ ] Correct start command used (from `railway.toml`)
- [ ] Required env vars set (from `docs/ref/SERVICES.md`)
- [ ] Health check passes (HTTP services only)
- [ ] No ERROR in last 5 min of logs
- [ ] Service staying up (not restart-looping)
- [ ] LOG_LEVEL not left at INFO after debugging

## Anti-Patterns

- **DO NOT** use service names from old docs -- always verify against `railway.toml`
- **DO NOT** curl worker services -- they have no HTTP endpoints (G-024)
- **DO NOT** set LOG_LEVEL=INFO permanently -- 500 log/sec limit (G-020)
- **DO NOT** persist state to filesystem -- ephemeral storage (G-021)
- **DO NOT** assume `backtest` auto-deploys -- it has no watchPatterns (G-022)
