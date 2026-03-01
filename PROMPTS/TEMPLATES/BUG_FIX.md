# Bug Fix Template
> Fix bugs systematically: reproduce, find ALL instances of the pattern, fix everywhere, test.

## Pre-Load These Files

1. `.cursor/audit/000_AUDIT_INDEX.md` -- find the relevant finding by component/severity
2. `.cursor/audit/NNN_*_findings.md` -- the specific finding for this bug (has code + recommended fix)
3. `docs/ref/GOTCHAS.md` -- check if a gotcha already covers this trap
4. The source file containing the bug
5. The corresponding test file in `tests/unit/` or `tests/integration/`

## Gotchas for This Task

- **G-030**: 17+ async/sync mixing P0s -- if your bug involves `database.session()`, read ASYNC_SYNC_FIX.md instead
- **G-031**: Paper trading fallback bug -- exceptions in execution caused silent mode switch
- **G-032**: Kill switch returns TRUE when DB is unreachable (correct behavior, not a bug)
- **G-033**: `database.get_session()` does not exist -- use `database.session()` or `database.async_session()`

## Decision Gates

| ASK before proceeding | EXECUTE autonomously |
|-----------------------|---------------------|
| Fix changes a public API or interface | Single-file fix within established patterns |
| Fix spans 3+ files or modules | Adding regression tests |
| Fix touches execution, risk, or trading logic | Updating audit finding status |
| Fix requires changing database schema | Running pytest |
| Root cause is unclear after investigation | Searching codebase for pattern |

## Workflow

1. **Read** the audit finding for this bug. Note: code location, error message, recommended fix.
2. **Reproduce**: write a failing test that triggers the bug. If no test possible, grep for the error pattern.
3. **Search the entire codebase** for the same pattern:
   ```
   grep -rn "PATTERN" src/ scripts/
   ```
4. **List ALL instances** found -- not just the reported one.
5. **Fix ALL instances**. Same bug pattern = same fix everywhere.
6. **Write a regression test** for each distinct fix location.
7. **Run pytest** for all affected modules:
   ```
   pytest tests/unit/[component]/ -v
   pytest tests/integration/ -v --tb=short
   ```
8. **Update audit finding** status if the bug came from `.cursor/audit/`.
9. **Check**: does this fix reveal a new gotcha? If so, add to `docs/ref/GOTCHAS.md`.

## Verification Checklist

- [ ] Failing test reproduces the original bug
- [ ] `grep -rn` finds zero remaining instances of the bad pattern
- [ ] All regression tests pass
- [ ] No new test failures introduced
- [ ] Audit finding file updated with fix status (if applicable)
- [ ] `docs/ref/GOTCHAS.md` updated if new trap discovered
- [ ] `docs/ref/DECISION_LOG.md` updated if approach was rejected and replaced

## Anti-Patterns

- **DO NOT** fix only the reported instance -- always search for the pattern across the codebase
- **DO NOT** use bare `except:` in fixes -- catch specific exceptions
- **DO NOT** mark an audit finding as fixed until tests pass
- **DO NOT** change behavior of code paths you didn't audit
- **DO NOT** silence errors to "fix" them -- fix the root cause
