# Polytrader

Quantitative trading platform for professional traders.

## Project Status

🚧 **Early Development** — Project structure is set up, implementation in progress.

## Setup

### Prerequisites

- Python 3.11 or higher
- PostgreSQL (or your preferred database)
- Virtual environment (recommended)

### Installation

1. Clone the repository:
```bash
git clone https://github.com/schabusflorian-ui/polytrader.git
cd polytrader
```

2. Create a virtual environment:
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -e ".[dev]"
```

4. Set up environment variables:
```bash
cp .env.example .env
# Edit .env with your configuration
```

5. Initialize database (when schema is ready):
```bash
# TBD: Database migration commands
```

### Development

Run tests:
```bash
pytest
```

Format code:
```bash
black src/ tests/
isort src/ tests/
ruff check src/ tests/ --fix
```

Type checking:
```bash
mypy src/
```

## Project Structure

```
polytrader/
├── src/polytrader/
│   ├── core/          # Domain models, shared types
│   ├── data/          # Market data ingestion, storage
│   ├── signals/       # Alpha signals, indicators
│   ├── risk/          # Position sizing, limits, exposure
│   ├── execution/     # Order management, broker integration
│   ├── backtest/      # Historical simulation engine
│   └── api/           # External interfaces (REST, WebSocket)
├── tests/             # Test suite
├── scripts/           # Operational scripts
├── notebooks/         # Research and analysis
└── config/            # Environment-specific configuration
```

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design and architectural decisions
- [CONVENTIONS.md](CONVENTIONS.md) — Code standards and conventions
- [CLAUDE.md](CLAUDE.md) — AI assistant working instructions
- [BACKLOG.md](BACKLOG.md) — Task tracking
- [SESSION_LOG.md](SESSION_LOG.md) — Development history

## License

MIT
