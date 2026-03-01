# Agent Specialization Templates

Read the relevant template **before starting** a task. Each template lists files to pre-load, workflow steps, and common mistakes to avoid.

## Which Template?

| Task | Template | When to Use |
|------|----------|-------------|
| Fix a bug | [BUG_FIX.md](BUG_FIX.md) | Any bug fix, especially audit-documented P0/P1 issues |
| Develop a strategy | [STRATEGY_DEV.md](STRATEGY_DEV.md) | New trading strategy from design through backtest |
| Deploy or diagnose Railway | [RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md) | Deploy, restart, diagnose, or manage any Railway service |
| Fix async/sync bugs | [ASYNC_SYNC_FIX.md](ASYNC_SYNC_FIX.md) | Fix `async with database.session()` or `database.get_session()` bugs |
| Validate data pipelines | [DATA_QUALITY.md](DATA_QUALITY.md) | Check data freshness, fix ingestion issues, validate pipelines |

## How Templates Work

1. **Pre-Load**: Read the listed files first to load context
2. **Gotchas**: Check the referenced G-NNN IDs in `docs/ref/GOTCHAS.md`
3. **Decision Gates**: Know when to ask vs execute autonomously
4. **Workflow**: Follow the numbered steps in order
5. **Verification**: Run every checklist item before considering the task done
6. **Anti-Patterns**: Final check against known mistakes

## Related

- **Gotchas reference**: `docs/ref/GOTCHAS.md` (all G-NNN IDs referenced by templates)
- **Audit findings**: `.cursor/audit/000_AUDIT_INDEX.md` (P0/P1 bug details)
- **Strategy agent prompts**: `PROMPTS/AGENTS/` (19 trading agent specializations)
- **Quick reference docs**: `docs/ref/` (services, Railway, APIs, decision log)
