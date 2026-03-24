# Contributing to Polytrader

## Development Setup

### Prerequisites

- Python 3.11+
- PostgreSQL 14+
- Redis (optional, for distributed caching)

### Installation

```bash
# Clone the repository
git clone https://github.com/schabusflorian-ui/polytrader.git
cd polytrader

# Create virtual environment
python -m venv .venv
source .venv/bin/activate

# Install with dev dependencies
pip install -e ".[dev]"

# Set up environment
cp .env.example .env
# Edit .env with your configuration
```

### Database Setup

See [docs/guides/POSTGRESQL_SETUP.md](docs/guides/POSTGRESQL_SETUP.md) for detailed instructions.

## Code Style

This project enforces consistent style via automated tooling configured in `pyproject.toml`:

| Tool | Purpose | Config |
|------|---------|--------|
| **black** | Code formatting | `line-length = 88` |
| **isort** | Import sorting | `profile = "black"` |
| **ruff** | Linting | E, W, F, I, B, C4, UP |
| **mypy** | Type checking | `strict` mode, Python 3.11 |

### Running Formatters

```bash
black src/ tests/
isort src/ tests/
ruff check src/ tests/ --fix
mypy src/
```

### Style Conventions

- Full type hints on all functions (enforced by mypy strict mode)
- Structured logging via `structlog` (never use `print()`)
- Pydantic models for all data validation
- Explicit imports (no `from module import *`)
- Decimal for monetary values, UTC for all timestamps

## Testing

```bash
# Run all unit tests
pytest tests/unit/

# Run with coverage
pytest tests/unit/ --cov=src/polytrader --cov-report=term-missing

# Run specific test markers
pytest -m "not slow and not network"

# Run a specific test file
pytest tests/unit/test_kelly_engine.py -v
```

### Test Markers

| Marker | Description |
|--------|-------------|
| `unit` | Fast, isolated unit tests |
| `integration` | Tests requiring database or external services |
| `slow` | Long-running tests |
| `network` | Tests requiring network access |
| `kelly` | Kelly engine tests |
| `performance` | Performance benchmarks |

### Testing Guidelines

- Every bug fix gets a regression test
- Unit tests for pure functions (signals, calculations, transformations)
- Integration tests for data pipelines
- Use `conftest.py` fixtures, don't duplicate test setup

## Git Workflow

### Branch Naming

```
feature/add-momentum-signal
fix/timestamp-timezone-bug
refactor/extract-risk-calculator
docs/update-api-reference
```

### Commit Messages

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
feat(signals): add RSI momentum indicator
fix(execution): handle partial fills correctly
test(risk): add position limit boundary tests
refactor(data): extract OHLCV normalization
docs(readme): add local development setup
```

### Pull Request Process

1. Create a feature branch from `main`
2. Make your changes with clear, incremental commits
3. Ensure all tests pass: `pytest tests/unit/`
4. Ensure code is formatted: `black --check src/ tests/`
5. Open a PR with a clear description of changes
6. Address review feedback

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for system design decisions and ADRs. Key principles:

- **Correctness over cleverness** — Readable, maintainable code
- **Explicit over implicit** — No magic, clear data flow
- **Fail fast, fail loud** — Validate early, actionable error messages
- **Separate signal from execution** — Alpha generation and order execution are different concerns

## Documentation

- Place docs in the appropriate `docs/` subdirectory (see [docs/README.md](docs/README.md))
- Update [docs/ref/GOTCHAS.md](docs/ref/GOTCHAS.md) when you discover non-obvious behaviors
- Update [docs/ref/DECISION_LOG.md](docs/ref/DECISION_LOG.md) when an approach is tried and rejected
