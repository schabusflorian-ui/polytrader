# Data Exploration Agent - Strategic Insights

## Overview

The Data Exploration Agent provides comprehensive analysis of Polymarket data to generate strategic, structural insights for strategy development. It focuses on system-wide patterns, statistical tools, and structural observations rather than individual market analysis.

## Key Principles

1. **Strategic Focus**: Insights that inform strategy development, not individual market recommendations
2. **Structural Observations**: System-wide patterns (e.g., "70% of markets are illiquid", "correlation clusters exist")
3. **Statistical Tools**: Reusable analysis tools (correlation matrices, covariance analysis, distribution analysis)
4. **Pattern Detection**: Cross-market patterns that inform strategy design

## Architecture

```
DataExplorationAgent
├── MarketStructureAnalyzer    # Liquidity, market types, distribution
├── StatisticalAnalyzer         # Correlation, covariance, distributions
├── PatternDetector            # Cross-market patterns, anomalies
├── StrategyInsightGenerator   # Strategic recommendations
└── ReportGenerator            # Structured output (JSON, CSV, HTML)
```

## Components

### 1. Market Structure Analyzer

**File**: `src/polytrader/data/exploration/market_structure.py`

Analyzes structural characteristics of the market ecosystem:

- **Liquidity Distribution**: Histogram of liquidity across all markets
  - Identify liquidity tiers (high/medium/low)
  - Calculate percentage of illiquid markets
  - Detect liquidity concentration patterns

- **Market Type Distribution**: Distribution of market types and categories
  - Binary vs multi-outcome markets
  - Category distribution
  - Market status distribution (open/closed/resolved)

- **Volume Analysis**: Trading volume patterns
  - Volume distribution (skewness, kurtosis)
  - Volume concentration (top 10% of markets)
  - Volume trends over time

- **Market Lifecycle**: Time-to-resolution patterns
  - Average market duration
  - Distribution of resolution times
  - Markets approaching resolution

### 2. Statistical Analyzer

**File**: `src/polytrader/data/exploration/statistical_analyzer.py`

Provides statistical analysis tools:

#### Correlation Analysis

- **Cross-Market Correlation Matrix**: Correlation between all market pairs
  - Calculate correlation coefficients (Pearson, Spearman)
  - Identify correlation clusters
  - Detect highly correlated market groups

- **Category Correlation**: Correlation within/between categories
  - Intra-category correlation (politics markets with politics)
  - Inter-category correlation (politics vs sports)

#### Covariance Analysis

- **Covariance Matrix**: Full covariance matrix for portfolio analysis
- **Factor Analysis**: Identify common factors driving correlations
- **Diversification Metrics**: Measure portfolio diversification potential

#### Distribution Analysis

- **Return Distributions**: Price change distributions
  - Normality tests (Shapiro-Wilk, Jarque-Bera)
  - Tail analysis (fat tails, skewness)
  - Regime-dependent distributions

- **Volatility Distributions**: Volatility patterns across markets
  - Volatility clustering
  - Volatility regimes

### 3. Pattern Detector

**File**: `src/polytrader/data/exploration/pattern_detector.py`

Detects cross-market patterns and anomalies:

#### Price Patterns

- **Price Movement Clustering**: Markets that move together
- **Mean Reversion Patterns**: Markets showing mean reversion
- **Trend Patterns**: Markets with persistent trends
- **Volatility Clustering**: Markets with similar volatility patterns

#### Temporal Patterns

- **Time-of-Day Effects**: Trading activity patterns
- **Day-of-Week Effects**: Weekly patterns
- **Event-Driven Patterns**: Price movements around events

#### Anomaly Detection

- **Price Anomalies**: Unusual price movements (Z-score based)
- **Volume Anomalies**: Unusual trading volume
- **Liquidity Anomalies**: Sudden liquidity changes

### 4. Strategy Insight Generator

**File**: `src/polytrader/data/exploration/strategy_insights.py`

Generates strategic recommendations:

#### Strategy Opportunities

- **Liquidity-Based Strategies**: Opportunities in illiquid markets
- **Correlation-Based Strategies**: Arbitrage opportunities
- **Volatility Strategies**: Markets suitable for volatility trading
- **Mean Reversion Opportunities**: Markets showing mean reversion

#### Risk Insights

- **Diversification Potential**: How well can portfolios be diversified
- **Correlation Risk**: Risk from correlated positions
- **Liquidity Risk**: Risk from illiquid markets

#### Market Regime Insights

- **Current Market Regime**: Overall market conditions
- **Regime Transitions**: When regimes change
- **Regime-Dependent Strategies**: Strategies for different regimes

### 5. Main Agent Class

**File**: `src/polytrader/data/exploration/exploration_agent.py`

Orchestrates all analysis components:

**Key Methods**:

- `analyze_market_structure()`: Run market structure analysis
- `analyze_statistics()`: Run statistical analysis
- `detect_patterns()`: Detect patterns
- `generate_insights()`: Generate strategic insights
- `generate_full_report()`: Generate comprehensive report
- `generate_report()`: Generate and save report to file

### 6. Report Generator

**File**: `src/polytrader/data/exploration/report_generator.py`

Generates structured reports in multiple formats:

- **JSON**: Machine-readable format
- **CSV**: Tabular data for analysis
- **HTML**: Human-readable reports
- **Markdown**: Documentation format

## Usage

### Python API

```python
from polytrader.data.exploration import DataExplorationAgent
from polytrader.core.types import Timeframe

# Initialize agent
agent = DataExplorationAgent()

# Run specific analyses
structure = agent.analyze_market_structure()
correlations = agent.analyze_statistics(correlation=True)
patterns = agent.detect_patterns()
insights = agent.generate_insights()

# Generate full report
report = agent.generate_full_report(
    include_correlation=True,
    include_covariance=False,
    include_distributions=False,
    timeframe=Timeframe.HOUR_1,
    days_back=30,
)

# Generate and save report
agent.generate_report(
    output_path="report.json",
    format="json",
    include_correlation=True,
    timeframe=Timeframe.HOUR_1,
    days_back=30,
)
```

### CLI Tool

**File**: `scripts/explore_data.py`

```bash
# Market structure analysis
python scripts/explore_data.py structure

# Statistical analysis
python scripts/explore_data.py statistics --correlation --timeframe 1h --days-back 30

# Pattern detection
python scripts/explore_data.py patterns --timeframe 1h --days-back 30

# Strategy insights
python scripts/explore_data.py insights

# Full analysis report
python scripts/explore_data.py full --output report.json

# Correlation analysis only
python scripts/explore_data.py correlation --timeframe 1h --days-back 30

# Liquidity analysis only
python scripts/explore_data.py liquidity
```

## Output Examples

### Market Structure Analysis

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

### Correlation Analysis

```json
{
  "average_correlation": 0.15,
  "correlation_clusters": [
    {
      "markets": ["market_1", "market_2", "market_3"],
      "avg_correlation": 0.75,
      "size": 3
    }
  ],
  "highly_correlated_pairs": [
    {
      "market_1": "market_1_outcome_1",
      "market_2": "market_2_outcome_1",
      "correlation": 0.89
    }
  ]
}
```

### Strategy Insights

```json
{
  "strategy_opportunities": {
    "liquidity_arbitrage": {
      "markets": 50,
      "recommendation": "Consider market-making in illiquid markets"
    },
    "correlation_arbitrage": {
      "opportunities": 12,
      "recommendation": "Monitor correlated markets for divergence"
    }
  },
  "risk_insights": {
    "diversification_score": 0.65,
    "correlation_risk": "medium",
    "liquidity_risk": "high"
  },
  "market_regime": {
    "regime": "mean_reverting",
    "description": "Markets showing mean reversion with moderate correlation"
  }
}
```

## Dependencies

- **numpy**: Matrix operations, statistical functions
- **pandas**: Data manipulation
- **scipy**: Statistical tests, correlation functions

## Integration Points

- **Database**: Uses existing repositories for data access
- **Market Data**: Uses `MarketRepository`, `OHLCVBarRepository`
- **Risk System**: Can integrate with Kelly engine for correlation analysis
- **Strategy Framework**: Provides insights for strategy development

## Performance Considerations

- Full analysis for 1000+ markets typically completes in < 5 minutes
- Correlation matrix calculation is optimized for large datasets
- Price data loading uses efficient database queries with limits
- Reports are generated incrementally to minimize memory usage

## Success Metrics

1. **Coverage**: Analyzes all markets in database
2. **Performance**: Full analysis completes in < 5 minutes for 1000+ markets
3. **Insights**: Generates actionable strategic recommendations
4. **Usability**: CLI tool is intuitive and well-documented

## Future Enhancements

- Real-time analysis updates
- Historical regime tracking
- Integration with strategy backtesting
- Advanced anomaly detection algorithms
- Machine learning-based pattern recognition
