# Run Data Exploration Analysis

## Quick Start

Run the exploration analysis and generate a report:

```bash
# Option 1: Use the convenience script
./scripts/run_exploration.sh

# Option 2: Run directly
source .venv/bin/activate
python scripts/explore_data.py full --output exploration_report.json --correlation --timeframe 1h --days-back 30
```

## What Gets Analyzed

The full report includes:

1. **Market Structure Analysis**
   - Liquidity distribution
   - Market type breakdown
   - Volume patterns
   - Market lifecycle

2. **Statistical Analysis**
   - Cross-market correlations
   - Correlation clusters
   - Highly correlated pairs

3. **Pattern Detection**
   - Mean reversion markets
   - Trending markets
   - Volatility clusters
   - Price anomalies

4. **Strategy Insights**
   - Strategy opportunities
   - Risk assessment
   - Market regime
   - Recommendations

## Report Formats

Generate reports in different formats:

```bash
# JSON (machine-readable)
python scripts/explore_data.py full --output report.json

# HTML (human-readable)
python scripts/explore_data.py full --output report.html --format html

# Markdown (documentation)
python scripts/explore_data.py full --output report.md --format markdown

# CSV (tabular data)
python scripts/explore_data.py full --output report.csv --format csv
```

## Individual Analyses

Run specific analyses:

```bash
# Market structure only
python scripts/explore_data.py structure

# Correlation analysis
python scripts/explore_data.py correlation --timeframe 1h --days-back 30

# Pattern detection
python scripts/explore_data.py patterns --timeframe 1h --days-back 30

# Strategy insights
python scripts/explore_data.py insights
```

## Expected Output

The report will be saved to `exploration_report.json` (or your specified filename) with:

- Summary statistics
- Structural observations
- Strategy recommendations
- Detailed analysis results

## Troubleshooting

### "Operation not permitted" Error

PostgreSQL connection is blocked. Make sure PostgreSQL is running:

```bash
# Check if PostgreSQL is running
pg_isready -h localhost -p 5432

# If not, start it
export PATH="/opt/homebrew/opt/postgresql@14/bin:$PATH"
pg_ctl -D /opt/homebrew/var/postgresql@14 -l /opt/homebrew/var/log/postgresql@14.log start
```

### "No markets found"

Your database may not have market data yet. Populate markets first:

```bash
python scripts/populate_markets.py
```

### "Insufficient data for correlation"

You need price data (OHLCV bars) for correlation analysis. Backfill data:

```bash
python scripts/backfill_historical.py --all --timeframe 1h --days 30
```

## Next Steps

After generating the report:

1. Review the strategic recommendations
2. Check risk insights
3. Identify strategy opportunities
4. Use insights to inform strategy development
