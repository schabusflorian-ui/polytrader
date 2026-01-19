# Kelly Engine Test Runner

Two test runner scripts are available for running Kelly engine tests:

## 1. Bash Script (`scripts/run_kelly_tests.sh`)

**Usage:**
```bash
# Run unit tests (default)
./scripts/run_kelly_tests.sh

# Run with options
./scripts/run_kelly_tests.sh --unit --coverage --verbose
./scripts/run_kelly_tests.sh --integration
./scripts/run_kelly_tests.sh --all --coverage
./scripts/run_kelly_tests.sh --quick  # Stop on first failure
./scripts/run_kelly_tests.sh --help
```

**Features:**
- ✅ Color-coded output
- ✅ Automatic PYTHONPATH setup
- ✅ Dependency checking
- ✅ Coverage reporting
- ✅ Multiple test type options

## 2. Python Script (`scripts/run_kelly_tests.py`)

**Usage:**
```bash
# Run unit tests (default)
python scripts/run_kelly_tests.py

# Run with options
python scripts/run_kelly_tests.py --unit --coverage --verbose
python scripts/run_kelly_tests.py --integration
python scripts/run_kelly_tests.py --all --coverage
python scripts/run_kelly_tests.py --list  # List all test files
python scripts/run_kelly_tests.py --help
```

**Features:**
- ✅ Cross-platform (Windows/Mac/Linux)
- ✅ Better error handling
- ✅ List test files
- ✅ Automatic PYTHONPATH setup
- ✅ Dependency checking
- ✅ Coverage reporting

## Quick Start

### 1. Install Dependencies
```bash
pip install -e ".[dev]"
```

### 2. Run Tests

**Bash (Mac/Linux):**
```bash
./scripts/run_kelly_tests.sh --unit
```

**Python (All platforms):**
```bash
python scripts/run_kelly_tests.py --unit
```

## Test Types

### Unit Tests
Tests individual components in isolation:
- Config validation
- Models
- Probability calibration
- Correlation estimation
- Fractional scaling
- Constraint enforcement
- Portfolio optimization
- Rebalancing
- Liquidity analysis
- Robust Kelly
- Tail risk management
- Orderbook-aware sizing
- CLV tracking
- Regime detection
- Bankroll management
- Metrics collection

**Run:**
```bash
./scripts/run_kelly_tests.sh --unit
# or
python scripts/run_kelly_tests.py --unit
```

### Integration Tests
Tests full engine integration:
- End-to-end bet sizing flow
- Multiple active bets
- Portfolio optimization
- Full engine workflow

**Run:**
```bash
./scripts/run_kelly_tests.sh --integration
# or
python scripts/run_kelly_tests.py --integration
```

### All Tests
Runs unit + integration + backtest tests.

**Run:**
```bash
./scripts/run_kelly_tests.sh --all
# or
python scripts/run_kelly_tests.py --all
```

## Coverage Reporting

Generate HTML coverage reports:

```bash
./scripts/run_kelly_tests.sh --unit --coverage
# or
python scripts/run_kelly_tests.py --unit --coverage
```

Then open:
```bash
open htmlcov/index.html
```

## Options

### Common Options

| Option | Description |
|--------|-------------|
| `--unit` | Run only unit tests (default) |
| `--integration` | Run only integration tests |
| `--all` | Run all tests |
| `--coverage` | Generate coverage report |
| `--verbose` or `-v` | Verbose output |
| `--quick` or `-x` | Stop on first failure |
| `--help` or `-h` | Show help |

### Python Script Only

| Option | Description |
|--------|-------------|
| `--list` | List all test files |

## Examples

### Quick Test Run
```bash
# Run unit tests, stop on first failure
./scripts/run_kelly_tests.sh --unit --quick
```

### Full Coverage Report
```bash
# Run all tests with coverage
./scripts/run_kelly_tests.sh --all --coverage
```

### Verbose Integration Tests
```bash
# Run integration tests with verbose output
python scripts/run_kelly_tests.py --integration --verbose
```

### List Test Files
```bash
# See all available test files
python scripts/run_kelly_tests.py --list
```

## Troubleshooting

### "pytest not found"
```bash
pip install -e ".[dev]"
```

### "ModuleNotFoundError: No module named 'polytrader'"
The script automatically sets PYTHONPATH. If you're running pytest directly:
```bash
export PYTHONPATH=src:$PYTHONPATH
pytest tests/unit/test_kelly_*.py
```

### Segmentation Fault
This is usually an environment issue. Try:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
./scripts/run_kelly_tests.sh --unit
```

### Tests Fail to Import
Make sure dependencies are installed:
```bash
pip install numpy scipy pydantic-settings pytest pytest-cov
```

## Test File Structure

```
tests/
├── unit/
│   ├── test_kelly_config.py
│   ├── test_kelly_models.py
│   ├── test_kelly_probability_calibrator.py
│   ├── test_kelly_correlation_estimator.py
│   ├── test_kelly_fractional_scaler.py
│   ├── test_kelly_constraint_enforcer.py
│   ├── test_kelly_portfolio_optimizer.py
│   ├── test_kelly_rebalancer.py
│   ├── test_kelly_liquidity_analyzer.py          # NEW
│   ├── test_kelly_robust_kelly.py                # NEW
│   ├── test_kelly_tail_risk_manager.py           # NEW
│   ├── test_kelly_orderbook_aware_sizer.py       # NEW
│   ├── test_kelly_clv_tracker.py                 # NEW
│   ├── test_kelly_regime_detector.py             # NEW
│   ├── test_kelly_bankroll_manager.py            # NEW
│   └── test_kelly_metrics.py                    # NEW
├── integration/
│   └── test_kelly_engine.py
└── backtest/
    └── test_kelly_integration.py
```

## Continuous Integration

For CI/CD, use the Python script:

```yaml
# Example GitHub Actions
- name: Run Kelly Tests
  run: |
    pip install -e ".[dev]"
    python scripts/run_kelly_tests.py --all --coverage
```

## Next Steps

After running tests:
1. Review coverage report
2. Fix any failing tests
3. Add tests for missing coverage
4. Integrate with CI/CD pipeline
