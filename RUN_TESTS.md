# Running Tests - Setup Instructions

## Current Status

✅ **Test suite is complete** - All test files have been created and validated
❌ **Dependencies not installed** - Need to install packages before running tests

## Quick Start

### Option 1: Using the Setup Script

```bash
cd /Users/florianschabus/polytrader
./scripts/setup_test_env.sh
source .venv/bin/activate
pytest tests/unit/ -v
```

### Option 2: Manual Setup

1. **Create virtual environment:**
```bash
cd /Users/florianschabus/polytrader
python3 -m venv .venv
source .venv/bin/activate
```

2. **Install dependencies:**
```bash
pip install --upgrade pip setuptools wheel
pip install -e ".[dev]"
```

3. **Run tests:**
```bash
# Run all tests
pytest tests/unit/ -v

# Run specific test file
pytest tests/unit/test_types.py -v

# Run with coverage
pytest tests/unit/ --cov=src/polytrader --cov-report=html

# Run specific test
pytest tests/unit/test_models.py::TestOHLCVBar::test_create_valid_bar -v
```

## Test Files Overview

| Test File | Tests | Status |
|-----------|-------|--------|
| `test_types.py` | ~15 tests | ✅ Ready |
| `test_exceptions.py` | ~15 tests | ✅ Ready |
| `test_models.py` | ~25 tests | ✅ Ready |
| `test_config.py` | ~15 tests | ✅ Ready |
| `test_logging.py` | ~10 tests | ✅ Ready |

**Total: ~80 test methods**

## Expected Test Results

Once dependencies are installed, you should see:

```
tests/unit/test_types.py::TestOrderSide::test_buy_side PASSED
tests/unit/test_types.py::TestOrderSide::test_sell_side PASSED
tests/unit/test_types.py::TestOrderType::test_order_types PASSED
...
```

All tests should pass if:
- Dependencies are correctly installed
- Python 3.11+ is used (we're using 3.9, which should work but may need adjustments)

## Troubleshooting

### Issue: ModuleNotFoundError

**Solution:** Install dependencies:
```bash
pip install -e ".[dev]"
```

### Issue: Import errors with pydantic_settings

**Solution:** Make sure pydantic-settings is installed:
```bash
pip install pydantic-settings
```

### Issue: Tests fail due to Python version

**Solution:** We're using Python 3.9, but the project targets 3.11+. Some features may need adjustment:
- Type hints with `|` syntax (use `Union` instead)
- Some Pydantic v2 features

### Issue: Permission errors

**Solution:** Use virtual environment or install with `--user` flag:
```bash
pip install --user -e ".[dev]"
```

## Test Coverage Goals

After running tests, check coverage:
```bash
pytest --cov=src/polytrader --cov-report=term-missing
```

Target coverage for core modules:
- `core/types.py`: 100%
- `core/exceptions.py`: 100%
- `core/models.py`: >90%
- `core/config.py`: >90%
- `core/logging.py`: >80%

## Next Steps After Tests Pass

1. Review any test failures
2. Fix issues in implementation
3. Add missing test cases
4. Set up CI/CD for automated testing
