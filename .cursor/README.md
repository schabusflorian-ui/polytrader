# Polytrader Audit System

This directory contains technical debt tracking and code audit findings.

## Quick Start

1. **Read the index first**: `000_AUDIT_INDEX.md`
2. **Check severity**: P0 (critical) → P1 (high) → P2 (medium) → P3 (low)
3. **Before working on a component**: Check if there are findings for it

## Files

| File | Contents |
|------|----------|
| `000_AUDIT_INDEX.md` | Master index with all findings summarized |
| `001_*` through `024_*` | Detailed findings per component |

## Severity Levels

| Level | Meaning | Action |
|-------|---------|--------|
| **P0** | Will crash in production | Fix immediately |
| **P1** | Incorrect behavior | Fix before deployment |
| **P2** | Code smell / edge case | Fix when touching the file |
| **P3** | Minor improvement | Fix as time permits |

## How to Use

### When Starting Work
```bash
# Check if your component has findings
grep -l "your_component" .cursor/audit/*.md
```

### When Fixing Issues
1. Read the relevant findings file
2. Follow the "Recommended Fix" section
3. Run the verification steps listed
4. Mark the finding as resolved in the index

### When Adding New Findings
1. Create `NNN_component_findings.md`
2. Add entry to `000_AUDIT_INDEX.md`
3. Include: problem, code showing bug, recommended fix, verification steps

## Current Status

See `000_AUDIT_INDEX.md` for the current count of P0/P1/P2/P3 issues.

## Related

- Main instructions: `../CLAUDE.md`
- Architecture: `../ARCHITECTURE.md`
- All docs: `../docs/README.md`
