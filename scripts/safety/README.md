# Safety Scripts

Scripts for testing and validating safety controls.

## validate_safety_controls.py

Comprehensive smoke test for all safety mechanisms. Use this to verify safety controls work correctly in any environment (local, staging, production).

### What It Tests

1. **Module Imports** - Verify all safety modules load correctly
2. **Configuration** - Test production, testing, and custom configs
3. **Kill Switch** - Test activation, deactivation, and trade blocking
4. **Position Limits** - Test per-market and total exposure limits
5. **Drawdown Monitor** - Test circuit breaker trips on excessive losses
6. **Rate Limiter** - Test order rate limiting and cooldown
7. **Compliance Checks** - Test market eligibility validation
8. **Audit Logger** - Test event logging
9. **Safety Integration** - Test complete end-to-end flow

### Usage

**Local testing:**
```bash
python scripts/safety/validate_safety_controls.py
```

**Railway testing:**
```bash
railway run --service paper-trading -- python scripts/safety/validate_safety_controls.py
```

### Expected Output

```
================================================================================
SAFETY CONTROLS VALIDATION - Starting
================================================================================

[TEST 1] Module Imports
--------------------------------------------------------------------------------
✓ PASS: Import safety modules
✓ PASS: SafetyConfig class exists
✓ PASS: SafetyControls class exists
...

[TEST 9] Safety Integration (End-to-End)
--------------------------------------------------------------------------------
✓ PASS: Valid trade passes all safety checks
✓ PASS: Order recorded successfully
...

================================================================================
SAFETY CONTROLS VALIDATION - Complete
================================================================================
Results: passed=45, failed=0, total=45
✓ All tests passed!
```

### Exit Codes

- `0` - All tests passed
- `1` - One or more tests failed

### Troubleshooting

**Import errors:**
- Ensure `src/polytrader` is in PYTHONPATH
- Install dependencies: `pip install -e .`

**Test failures:**
- Review error messages for specific failures
- Check logs for detailed stack traces
- Verify database connectivity (if needed)

### When to Run

- **Before deployment** - Ensure code changes didn't break safety
- **After deployment** - Verify safety works in production environment
- **After configuration changes** - Verify new limits are enforced
- **During incident investigation** - Verify safety controls are working

### Adding New Tests

To add a new test:

1. Add a new method to `SafetyValidationTest` class
2. Name it `test_<feature_name>`
3. Call it from `run_all_tests()`
4. Use `self.assert_true()` and `self.assert_false()` for assertions

Example:
```python
def test_my_feature(self) -> None:
    """Test X: Verify my feature works."""
    logger.info("\n[TEST X] My Feature")
    logger.info("-" * 80)

    try:
        # Your test code here
        self.assert_true(True, "Feature works correctly")
    except Exception as e:
        self.assert_true(False, f"Feature test failed: {e}")
```
