# Agent Deployment - Quick Instruction

## One Sentence for Other Agents

**Copy and use this sentence when instructing other agents**:

> **"Add your agent feature to `AGENT_DEPLOYMENT_TRACKER.md` under the template section with: Agent name, deployment status, feature flags, what's deployed, what's pending, and rollout steps."**

---

## What They Need to Provide

When an agent adds their feature, they should include:

1. **Agent name** (e.g., "Agent 12: Signal Validation")
2. **Deployment status** (Deployed/Partially Deployed/Not Deployed)
3. **Feature flags** (name and default value)
4. **What's deployed** (list of components)
5. **What's pending** (checklist of remaining tasks)
6. **Rollout steps** (enable, monitor, rollback commands)

---

## Template Location

The template is in `AGENT_DEPLOYMENT_TRACKER.md` under the section:
**"Template for New Agents"**

---

## Example Usage

**Tell another agent**:
> "You just deployed feature X. Add your agent feature to `AGENT_DEPLOYMENT_TRACKER.md` under the template section with: Agent name, deployment status, feature flags, what's deployed, what's pending, and rollout steps."

**They copy the template and fill it in**:
```markdown
### Agent 12: Signal Validation

**Status**: Deployed  
**Feature Flag**: `USE_SIGNAL_VALIDATION` (default: OFF)  
**Risk Level**: MINIMAL

**What's Deployed**:
- Validation engine
- Performance tracking
- API endpoints

**What's Pending**:
- [ ] Enable in production
- [ ] Collect 30 days data

**To Enable**:
```bash
export USE_SIGNAL_VALIDATION=true
systemctl restart polytrader-api
```
```

---

## Quick Reference

- **File**: `AGENT_DEPLOYMENT_TRACKER.md`
- **Location**: Project root
- **Purpose**: Central tracking for all agent deployments
- **Instructions**: One sentence above ☝️
