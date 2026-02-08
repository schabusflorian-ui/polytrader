# Railway Safety Validation Guide

**Purpose:** Validate safety controls on your Railway deployment

**Created:** 2026-02-08

---

## Quick Validation (Copy-Paste)

Since the scripts directory may not be deployed to Railway, use this inline validation command:

### Step 1: Test Safety Module Imports

```bash
railway run python -c "
from polytrader.safety import (
    SafetyConfig,
    SafetyControls,
    ComplianceChecker,
    AuditLogger,
    get_safety_controls,
    get_compliance_checker,
    get_audit_logger,
)
print('✓ All safety modules imported successfully')
print('✓ SafetyConfig:', SafetyConfig)
print('✓ SafetyControls:', SafetyControls)
print('✓ ComplianceChecker:', ComplianceChecker)
print('✓ AuditLogger:', AuditLogger)
"
```

**Expected:** All modules import without errors

---

### Step 2: Test Production Configuration

```bash
railway run python -c "
from polytrader.safety import SafetyConfig

config = SafetyConfig.production()
print('✓ Production config created')
print(f'  Max position per market: \${config.max_position_size_per_market}')
print(f'  Max total exposure: \${config.max_total_exposure}')
print(f'  Max daily drawdown: {config.max_daily_drawdown_pct:.1%}')
print(f'  Max orders per minute: {config.max_orders_per_minute}')
print(f'  Min liquidity: \${config.min_liquidity}')

assert config.max_position_size_per_market == 50.0, 'Position limit incorrect'
assert config.max_daily_drawdown_pct == 0.03, 'Daily drawdown incorrect'
print('✓ All configuration values correct')
"
```

**Expected:** Production config values match (see output above)

---

### Step 3: Test Kill Switch

```bash
railway run python -c "
from polytrader.safety import SafetyConfig, get_safety_controls
from polytrader.safety import safety_controls

# Reset global instance
safety_controls._safety_controls = None

config = SafetyConfig.testing()
safety = get_safety_controls(config)

# Test initial state
assert not safety.is_kill_switch_active(), 'Kill switch should be inactive initially'
print('✓ Kill switch initially inactive')

# Test activation
safety.activate_kill_switch('Railway test', 'validation_script')
assert safety.is_kill_switch_active(), 'Kill switch should be active'
print('✓ Kill switch activates correctly')

# Test blocking trades
allowed, reason = safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=100.0,
    current_positions=[],
    portfolio_value=10000.0,
)
assert not allowed, 'Kill switch should block trades'
assert 'kill switch' in reason.lower(), 'Reason should mention kill switch'
print('✓ Kill switch blocks trades')

# Test deactivation
safety.deactivate_kill_switch('validation_script')
assert not safety.is_kill_switch_active(), 'Kill switch should be inactive'
print('✓ Kill switch deactivates correctly')

print('✓✓✓ KILL SWITCH TEST PASSED')
"
```

**Expected:** All assertions pass, no errors

---

### Step 4: Test Position Limits

```bash
railway run python -c "
from polytrader.safety import SafetyConfig, get_safety_controls
from polytrader.safety import safety_controls

safety_controls._safety_controls = None

config = SafetyConfig(
    max_position_size_per_market=100.0,
    max_total_exposure=1000.0,
)
safety = get_safety_controls(config)

# Test within limits
allowed, _ = safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=50.0,
    current_positions=[],
    portfolio_value=10000.0,
)
assert allowed, 'Position within limits should be allowed'
print('✓ Position within limits allowed')

# Test exceeding per-market limit
current_positions = [
    {'market_id': '0x123', 'outcome_id': 'NO', 'value': 80.0, 'category': 'Politics'}
]
allowed, reason = safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=30.0,
    current_positions=current_positions,
    portfolio_value=10000.0,
)
assert not allowed, 'Per-market limit should be enforced'
assert 'limit' in reason.lower(), 'Reason should mention limit'
print('✓ Per-market limit enforced')

print('✓✓✓ POSITION LIMITS TEST PASSED')
"
```

**Expected:** All assertions pass

---

### Step 5: Test Circuit Breaker

```bash
railway run python -c "
from polytrader.safety import SafetyConfig, get_safety_controls
from polytrader.safety import safety_controls

safety_controls._safety_controls = None

config = SafetyConfig(max_daily_drawdown_pct=0.05)
safety = get_safety_controls(config)

# Set high water mark
safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=50.0,
    current_positions=[],
    portfolio_value=10000.0,
)
print('✓ High water mark set')

# Test within limits
allowed, _ = safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=50.0,
    current_positions=[],
    portfolio_value=9700.0,
)
assert allowed, 'Trading within drawdown limit should be allowed'
print('✓ Trading allowed within drawdown limit')

# Test exceeding limits
allowed, reason = safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=50.0,
    current_positions=[],
    portfolio_value=9400.0,
)
assert not allowed, 'Circuit breaker should trip'
assert safety.is_circuit_breaker_tripped(), 'Circuit breaker should be tripped'
assert 'drawdown' in reason.lower(), 'Reason should mention drawdown'
print('✓ Circuit breaker trips on excessive drawdown')

print('✓✓✓ CIRCUIT BREAKER TEST PASSED')
"
```

**Expected:** Circuit breaker trips correctly

---

### Step 6: Test Compliance Checks

```bash
railway run python -c "
from polytrader.safety import SafetyConfig, get_compliance_checker
from polytrader.safety import compliance_checks
from datetime import datetime, timedelta, timezone

compliance_checks._compliance_checker = None

config = SafetyConfig(min_liquidity=1000.0)
checker = get_compliance_checker(config)

# Test valid market
valid_market = {
    'id': '0x123',
    'status': 'open',
    'end_date': datetime.now(timezone.utc) + timedelta(days=7),
    'liquidity': 5000.0,
    'volume_24h': 1000.0,
    'outcomes': [{'id': 'YES', 'price': 0.50}],
}
allowed, _ = checker.check_market_eligibility(valid_market, 'YES')
assert allowed, 'Valid market should pass'
print('✓ Valid market passes compliance')

# Test low liquidity
low_liq_market = {
    'id': '0x456',
    'status': 'open',
    'end_date': datetime.now(timezone.utc) + timedelta(days=7),
    'liquidity': 500.0,
    'volume_24h': 1000.0,
    'outcomes': [{'id': 'YES', 'price': 0.50}],
}
allowed, reason = checker.check_market_eligibility(low_liq_market, 'YES')
assert not allowed, 'Low liquidity should be rejected'
assert 'liquidity' in reason.lower(), 'Reason should mention liquidity'
print('✓ Low liquidity market rejected')

print('✓✓✓ COMPLIANCE CHECKS TEST PASSED')
"
```

**Expected:** Compliance checks work correctly

---

### Step 7: Test Audit Logger

```bash
railway run python -c "
from polytrader.safety import get_audit_logger
from polytrader.safety import audit_logger

audit_logger._audit_logger = None

audit = get_audit_logger()

# Test logging (should not raise exceptions)
audit.log_signal_generated(
    signal_id='test_signal_1',
    market_id='0x123',
    outcome_id='YES',
    strategy='test_strategy',
    direction='BUY',
    strength=0.7,
    confidence=0.8,
)
print('✓ Signal generation logged')

audit.log_trade_decision(
    signal_id='test_signal_1',
    market_id='0x123',
    decision='execute',
    reason='All checks passed',
    safety_checks={'kill_switch': True},
    compliance_checks={'liquidity': True},
)
print('✓ Trade decision logged')

audit.log_kill_switch_activation(
    reason='Test',
    triggered_by='validation_script',
)
print('✓ Kill switch activation logged')

print('✓✓✓ AUDIT LOGGER TEST PASSED')
"
```

**Expected:** All logging methods work without errors

---

### Step 8: Full Integration Test

```bash
railway run python -c "
from polytrader.safety import SafetyConfig, get_safety_controls
from polytrader.safety import safety_controls

safety_controls._safety_controls = None

config = SafetyConfig.testing()
safety = get_safety_controls(config)

# Test complete flow
current_positions = []
portfolio_value = 10000.0

allowed, reason = safety.check_pre_trade_safety(
    signal_market_id='0x123',
    signal_outcome_id='YES',
    proposed_position_size=100.0,
    current_positions=current_positions,
    portfolio_value=portfolio_value,
)
assert allowed, f'Valid trade should pass: {reason}'
print('✓ Valid trade passes all safety checks')

# Record order
safety.record_order_submitted(100.0)
print('✓ Order recorded successfully')

# Get safety status
status = safety.get_safety_status(portfolio_value)
assert 'kill_switch' in status
assert 'circuit_breaker' in status
assert 'rate_limiter' in status
assert 'trading_allowed' in status
assert status['trading_allowed'] is True
print('✓ Safety status retrieved')

print('✓✓✓ INTEGRATION TEST PASSED')
print()
print('=' * 80)
print('ALL RAILWAY SAFETY VALIDATION TESTS PASSED')
print('=' * 80)
print('✓ Your safety controls are working correctly on Railway!')
"
```

**Expected:** All tests pass, final success message

---

## Validation Checklist

After running all commands, verify:

- [ ] All imports successful
- [ ] Production config correct
- [ ] Kill switch works (activate/deactivate/block)
- [ ] Position limits enforced
- [ ] Circuit breaker trips on drawdown
- [ ] Compliance checks reject bad markets
- [ ] Audit logging works
- [ ] Full integration test passes

---

## If Tests Fail

### Import Errors

**Problem:** `ModuleNotFoundError: No module named 'polytrader.safety'`

**Solution:**
1. Check if code is deployed: `railway logs | grep "safety"`
2. Verify deployment: `git push` to redeploy
3. Check build logs: `railway logs --service <your-service>`

### Configuration Errors

**Problem:** Configuration values incorrect

**Solution:**
1. Check code version: Ensure latest code deployed
2. Review `src/polytrader/safety/config.py`
3. Redeploy if needed

### Database Connection Errors

**Problem:** Can't connect to database

**Solution:**
1. Check env vars: `railway vars`
2. Verify `DATABASE_URL` is set
3. Test connection: `railway run python -c "import os; print(os.getenv('DATABASE_URL')[:20])"`

### Timeout Errors

**Problem:** Commands timeout

**Solution:**
1. Increase timeout in Railway settings
2. Check service health: `railway status`
3. Review logs: `railway logs`

---

## Next Steps After Validation

### If All Tests Pass ✓

You're ready for the [Pre-Go-Live Checklist](PRE_GO_LIVE_CHECKLIST.md)!

**Proceed to:**
1. Complete configuration review
2. Set up monitoring & alerts
3. Configure secrets management
4. Run paper trading for 7 days
5. Final sign-off

### If Any Test Fails ✗

**Do NOT proceed to production until all tests pass.**

**Troubleshooting order:**
1. Fix the specific failing test
2. Redeploy to Railway
3. Re-run all validation tests
4. Document what was fixed

---

## Monitoring After Validation

Even after successful validation, monitor for:
- Kill switch activations
- Circuit breaker trips
- Position limit rejections
- Rate limit hits
- Compliance violations

**Set up alerts** for these events before going live.

---

## Reference

- [Operational Runbooks](OPERATIONAL_RUNBOOKS.md)
- [Incident Response Playbook](INCIDENT_RESPONSE_PLAYBOOK.md)
- [Pre-Go-Live Checklist](PRE_GO_LIVE_CHECKLIST.md)
