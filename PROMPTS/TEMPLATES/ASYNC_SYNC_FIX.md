# Async/Sync Fix Template
> Fix the systematic async/sync mixing bugs: 17+ P0 instances across 6+ files.

## Pre-Load These Files

1. `.cursor/audit/020_async_sync_mixing_findings.md` -- all instances cataloged with file, line, code
2. `.cursor/audit/021_database_session_patterns_findings.md` -- related session lifecycle issues
3. `src/polytrader/data/storage/database.py` (lines 263-320) -- `session()` and `async_session()` definitions
4. `docs/ref/GOTCHAS.md` -- read G-030 through G-033

## The Two Bugs

**Bug A: `async with database.session()`**
`session()` is decorated with `@contextmanager` (sync). Using `async with` raises:
`TypeError: 'contextmanager' object does not support the asynchronous context manager protocol`
Fix: use `with database.session()` (if sync context) or `async with database.async_session()` (if async context).

**Bug B: `database.get_session()`**
This method does NOT EXIST on the `Database` class.
Fix: use `database.session()` (sync) or `database.async_session()` (async).

## Gotchas for This Task

- **G-030**: 17+ instances documented in audit/020. Check it before touching any async code.
- **G-033**: `database.get_session()` is called in multiple files but doesn't exist.

## Decision Gates

| ASK before proceeding | EXECUTE autonomously |
|-----------------------|---------------------|
| Whether a method should be sync vs async (architectural) | Replacing known bad patterns per audit |
| Converting an entire module from sync to async | Adding tests for fixed methods |

## Workflow

1. **Read** `.cursor/audit/020_async_sync_mixing_findings.md` -- it lists every instance.
2. **For each instance**, determine if the surrounding code is sync or async:
   - Is the function `async def`? Does it use `await` inside the session block?
   - If yes: use `async with database.async_session() as session:`
   - If no: use `with database.session() as session:`
3. **Search for NEW instances** not in the audit:
   ```
   grep -rn "async with.*\.session()" src/ scripts/
   grep -rn "\.get_session()" src/ scripts/
   ```
4. **Fix all instances**. Batch the same pattern together.
5. **Write or update tests** for each modified method.
6. **Run pytest** for all affected modules:
   ```
   pytest tests/ -v --tb=short -k "[affected_module]"
   ```
7. **Update** audit finding 020 with fix status.

## Verification Checklist

- [ ] `grep -rn "async with.*database\.session()" src/ scripts/` returns zero results
- [ ] `grep -rn "\.get_session()" src/ scripts/` returns zero results
- [ ] All `async with` blocks use `async_session()`, not `session()`
- [ ] All sync `with` blocks use `session()`, not `async_session()`
- [ ] Tests pass for all modified files
- [ ] Audit finding 020 updated with completion status

## Anti-Patterns

- **DO NOT** blindly change all `session()` to `async_session()` -- check if the calling code is actually async
- **DO NOT** create a new `get_session()` method -- use the existing correct patterns
- **DO NOT** fix instances one-at-a-time in separate commits -- batch all instances of the same pattern
- **DO NOT** store database sessions as instance variables -- creates connection leaks
