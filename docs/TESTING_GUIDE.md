# Testing Guide

**How to run integration tests and handle common blockers**

---

## Quick Start

### Run All Tests (Skip Network & Kelly)
```bash
SKIP_NETWORK_TESTS=true SKIP_KELLY_TESTS=true python3 -m pytest tests/ -v
```

### Run Only Unit Tests
```bash
python3 -m pytest tests/unit/ -v
```

### Run Integration Tests (Requires Network)
```bash
# With network access
python3 -m pytest tests/integration/ -v

# Skip network tests
SKIP_NETWORK_TESTS=true python3 -m pytest tests/integration/ -v -m "not network"
```

### Run Specific Test Categories
```bash
# Only network tests (requires API access)
python3 -m pytest tests/ -v -m "network"

# Skip network tests
python3 -m pytest tests/ -v -m "not network"

# Skip kelly tests (avoid segfault)
python3 -m pytest tests/ -v -m "not kelly"

# Only integration tests (no network)
SKIP_NETWORK_TESTS=true python3 -m pytest tests/integration/ -v -m "not network"
```

---

## Common Blockers & Solutions

### 1. Network Access Required

**Problem**: Integration tests need to connect to Polymarket APIs (Gamma, CLOB, Data, WebSocket)

**Solutions**:

#### Option A: Skip Network Tests (Recommended for CI/CD)
```bash
SKIP_NETWORK_TESTS=true python3 -m pytest tests/ -v
```

#### Option B: Run with Network Access
```bash
# Tests will connect to real APIs
python3 -m pytest tests/integration/ -v

# Or use pytest marker
python3 -m pytest tests/ -v -m "network"
```

#### Option C: Use Mocks (Future Enhancement)
We can add `responses` or `httpx` mocking for API calls. This would allow tests to run without network access.

**Environment Variable**:
```bash
export SKIP_NETWORK_TESTS=true  # Skip all network tests
```

---

### 2. Numpy Segfault on macOS

**Problem**: Segmentation fault when importing `polytrader.risk.polymarket.kelly` on macOS with Python 3.9.6

**Solutions**:

#### Option A: Skip Kelly Tests (Recommended)
```bash
SKIP_KELLY_TESTS=true python3 -m pytest tests/ -v
```

#### Option B: Use Pytest Marker
```bash
python3 -m pytest tests/ -v -m "not kelly"
```

#### Option C: Upgrade Python/numpy
```bash
# Use Python 3.10+ or upgrade numpy
python3.10 -m pytest tests/ -v
```

**Environment Variable**:
```bash
export SKIP_KELLY_TESTS=true  # Skip all kelly tests
```

---

### 3. PostgreSQL Not Running

**Problem**: Database-dependent tests fail with connection errors

**Solutions**:

#### Option A: Use SQLite for Tests
```bash
# Tests use SQLite by default (see test fixtures)
python3 -m pytest tests/integration/ -v
```

#### Option B: Start PostgreSQL
```bash
# macOS
brew services start postgresql@14

# Linux
sudo systemctl start postgresql

# Then run tests
python3 -m pytest tests/integration/ -v
```

#### Option C: Use Test Database URL
```bash
TEST_DATABASE_URL=sqlite:///./test_polytrader.db python3 -m pytest tests/integration/ -v
```

---

## Test Markers

Tests are automatically marked based on their location and imports:

- `@pytest.mark.integration` - Integration tests
- `@pytest.mark.network` - Tests requiring network access
- `@pytest.mark.kelly` - Tests using kelly engine

### Manual Marking

You can also manually mark tests:

```python
@pytest.mark.network
def test_api_call():
    """This test requires network access."""
    pass

@pytest.mark.kelly
def test_kelly_engine():
    """This test uses kelly engine."""
    pass
```

---

## Running Tests in Different Environments

### Local Development
```bash
# Run all tests (skip network & kelly if needed)
SKIP_NETWORK_TESTS=true SKIP_KELLY_TESTS=true python3 -m pytest tests/ -v

# Run specific test file
python3 -m pytest tests/integration/test_account_integration.py -v
```

### CI/CD Pipeline
```bash
# Skip network and kelly tests by default
SKIP_NETWORK_TESTS=true SKIP_KELLY_TESTS=true python3 -m pytest tests/ -v --cov=src --cov-report=html
```

### With Network Access
```bash
# Run all tests including network tests
python3 -m pytest tests/ -v

# Or explicitly include network tests
python3 -m pytest tests/ -v -m "network"
```

---

## Test Categories

### Unit Tests
- Location: `tests/unit/`
- No network required
- No database required (usually)
- Fast execution

```bash
python3 -m pytest tests/unit/ -v
```

### Integration Tests
- Location: `tests/integration/`
- May require network access
- Usually require database
- Slower execution

```bash
# Without network
SKIP_NETWORK_TESTS=true python3 -m pytest tests/integration/ -v

# With network
python3 -m pytest tests/integration/ -v
```

### Backtest Tests
- Location: `tests/backtest/`
- May use kelly engine
- Usually require database

```bash
# Skip kelly tests
SKIP_KELLY_TESTS=true python3 -m pytest tests/backtest/ -v
```

---

## Troubleshooting

### Import Errors
```bash
# Check if imports work
python3 -c "from polytrader.data.storage.repositories.order_repository import OrderRepository; print('OK')"
```

### Database Errors
```bash
# Use SQLite for tests
TEST_DATABASE_URL=sqlite:///./test.db python3 -m pytest tests/ -v
```

### SSL/Network Errors
```bash
# Skip network tests
SKIP_NETWORK_TESTS=true python3 -m pytest tests/ -v
```

### Segfaults
```bash
# Skip kelly tests
SKIP_KELLY_TESTS=true python3 -m pytest tests/ -v
```

---

## Best Practices

1. **Always skip network tests in CI/CD** unless you have API keys configured
2. **Skip kelly tests on macOS** if you encounter segfaults
3. **Use SQLite for tests** unless you specifically need PostgreSQL features
4. **Run unit tests frequently** - they're fast and don't require external dependencies
5. **Run integration tests before commits** - but skip network tests if needed

---

## Example Test Runs

### Quick Check (No Network, No Kelly)
```bash
SKIP_NETWORK_TESTS=true SKIP_KELLY_TESTS=true python3 -m pytest tests/ -v --tb=short
```

### Full Integration Test (With Network)
```bash
python3 -m pytest tests/integration/ -v --tb=short
```

### Test New Fixes
```bash
# Test order reconciliation
SKIP_NETWORK_TESTS=true python3 -m pytest tests/integration/ -k "reconciliation" -v

# Test position sync
SKIP_NETWORK_TESTS=true python3 -m pytest tests/integration/ -k "position" -v

# Test account equity
SKIP_NETWORK_TESTS=true python3 -m pytest tests/integration/ -k "equity" -v
```

---

## Environment Variables Summary

| Variable | Default | Description |
|----------|---------|-------------|
| `SKIP_NETWORK_TESTS` | `false` | Skip all tests marked with `@pytest.mark.network` |
| `SKIP_KELLY_TESTS` | `false` | Skip all tests marked with `@pytest.mark.kelly` |
| `TEST_DATABASE_URL` | `sqlite:///./test_polytrader.db` | Database URL for tests |

---

## Next Steps

1. **Add API Mocking** - Use `responses` or `httpx` to mock API calls
2. **Fix Numpy Issue** - Upgrade Python or numpy to fix segfault
3. **Add More Unit Tests** - Test new services without network access
4. **CI/CD Integration** - Configure CI to skip network/kelly tests by default
