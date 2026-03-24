# Data Exploration Agent - Quick Start

## Prerequisites

Before running the exploration agent, ensure:

1. **Database is running**: PostgreSQL server must be accessible
2. **Database has data**: Markets and price data should be populated
3. **Virtual environment is activated**: `source .venv/bin/activate`

## Quick Start

### 1. Check Database Connection

```bash
# Check if PostgreSQL is running
python scripts/check_postgresql_health.py

# Or check database directly
psql -h localhost -U user -d polytrader -c "SELECT COUNT(*) FROM markets;"
```

### 2. Run Market Structure Analysis

```bash
# Basic structure analysis
python scripts/explore_data.py structure

# This will show:
# - Total markets
# - Liquidity distribution
# - Market type breakdown
# - Volume analysis
```

### 3. Run Correlation Analysis

```bash
# Correlation analysis (requires price data)
python scripts/explore_data.py correlation --timeframe 1h --days-back 30

# This will show:
# - Average correlation between markets
# - Correlation clusters
# - Highly correlated pairs
```

### 4. Generate Full Report

```bash
# Generate comprehensive report
python scripts/explore_data.py full --output exploration_report.json

# Or in different formats:
python scripts/explore_data.py full --output report.html --format html
python scripts/explore_data.py full --output report.md --format markdown
python scripts/explore_data.py full --output report.csv --format csv
```

## Available Commands

| Command | Description | Example |
|---------|-------------|---------|
| `structure` | Market structure analysis | `python scripts/explore_data.py structure` |
| `statistics` | Statistical analysis | `python scripts/explore_data.py statistics --correlation` |
| `patterns` | Pattern detection | `python scripts/explore_data.py patterns` |
| `insights` | Strategy insights | `python scripts/explore_data.py insights` |
| `full` | Complete report | `python scripts/explore_data.py full --output report.json` |
| `correlation` | Correlation only | `python scripts/explore_data.py correlation` |
| `liquidity` | Liquidity only | `python scripts/explore_data.py liquidity` |

## Expected Output Examples

### Structure Analysis Output

```json
{
  "total_markets": 1250,
  "liquidity_analysis": {
    "illiquid_markets": 875,
    "illiquid_percentage": 70.0,
    "liquidity_distribution": {
      "high": 125,
      "medium": 250,
      "low": 875
    },
    "liquidity_concentration": 85.0
  },
  "market_type_distribution": {
    "market_types": {
      "binary": 1100,
      "multi": 150
    }
  }
}
```

### Strategy Insights Output

```json
{
  "strategy_opportunities": {
    "liquidity_arbitrage": {
      "markets": 50,
      "recommendation": "Consider market-making in illiquid markets"
    }
  },
  "risk_insights": {
    "diversification_score": 0.65,
    "correlation_risk": "medium",
    "liquidity_risk": "high"
  }
}
```

## Troubleshooting

### Database Connection Issues

**Error**: `connection to server at "localhost" failed: Operation not permitted`

**Solutions**:
1. Start PostgreSQL server:
   ```bash
   # macOS (Homebrew)
   brew services start postgresql
   
   # Linux
   sudo systemctl start postgresql
   ```

2. Check database URL in `.env`:
   ```bash
   DATABASE_URL=postgresql://user:password@localhost:5432/polytrader
   ```

3. Use SQLite for testing (modify `.env`):
   ```bash
   DATABASE_URL=sqlite:///./polytrader.db
   ```

### No Data Available

**Error**: `no_markets_found` or empty results

**Solutions**:
1. Populate markets:
   ```bash
   python scripts/populate_markets.py
   ```

2. Backfill price data:
   ```bash
   python scripts/backfill_historical.py --all --timeframe 1h --days 30
   ```

### Missing Dependencies

**Error**: `ModuleNotFoundError`

**Solution**:
```bash
source .venv/bin/activate
pip install -e ".[dev]"
```

## Next Steps

Once exploration is working:

1. **Review Insights**: Check strategy opportunities and risk assessments
2. **Export Reports**: Generate HTML/Markdown reports for documentation
3. **Integrate with Strategies**: Use insights to inform strategy development
4. **Schedule Regular Analysis**: Set up cron jobs for periodic exploration

## Python API Usage

You can also use the exploration agent programmatically:

```python
from polytrader.data.exploration import DataExplorationAgent
from polytrader.core.types import Timeframe

# Initialize agent
agent = DataExplorationAgent()

# Run analyses
structure = agent.analyze_market_structure()
correlations = agent.analyze_statistics(correlation=True)
patterns = agent.detect_patterns()
insights = agent.generate_insights()

# Generate full report
report = agent.generate_full_report(
    include_correlation=True,
    timeframe=Timeframe.HOUR_1,
    days_back=30,
)

# Save report
agent.generate_report("report.json", format="json")
```
