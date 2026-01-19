# Alternative Data Agent - Prompt

## Mission

Design and implement a flexible, extensible framework for integrating alternative data sources (beyond Polymarket) that can be used by trading strategies. Create the infrastructure for multi-source data aggregation, normalization, and strategy integration.

## Context

You are working on **Polytrader**, a quantitative trading platform for Polymarket prediction markets. The system currently focuses on Polymarket data, but strategies can benefit from **alternative data sources** to improve signal quality and edge detection.

### Current State

**What Exists:**
- ✅ Polymarket data integration (Gamma, CLOB, Data APIs)
- ✅ Database schema for Polymarket markets/outcomes/prices
- ✅ Data ingestion services for Polymarket
- ✅ Strategy framework that can use market data
- ✅ Repository pattern for data access

**What's Missing:**
- ❌ No framework for alternative data sources
- ❌ No data normalization across sources
- ❌ No multi-source data aggregation
- ❌ No strategy integration for alternative data
- ❌ No data source abstraction layer

### Potential Data Sources

**Examples to Consider:**
1. **Stock Market Data** (Yahoo Finance, Alpha Vantage, Polygon.io)
   - Stock prices, volumes, indicators
   - Correlations with prediction markets

2. **Weather Data** (OpenWeatherMap, NOAA)
   - Weather events affecting markets (sports, agriculture)

3. **Kalshi API** (Alternative prediction market)
   - Cross-market arbitrage opportunities
   - Market sentiment comparison

4. **News/Sentiment** (NewsAPI, Twitter API, Reddit)
   - Sentiment analysis
   - Event detection

5. **Economic Data** (FRED, World Bank)
   - Economic indicators
   - Macro trends

6. **Social Media** (Twitter, Reddit)
   - Trend detection
   - Sentiment analysis

**Note**: You don't need to implement all of these. Focus on creating a **flexible framework** that makes it easy to add new data sources later.

### Key Files

- **Data Layer**: `src/polytrader/data/`
  - `ingestion/` - Data ingestion services
  - `polymarket/` - Polymarket-specific clients
  - `storage/` - Database and repositories

- **Strategy Framework**: `src/polytrader/signals/polymarket/strategies/`
  - `base_strategy.py` - Base strategy interface
  - `strategy_context.py` - Context provided to strategies
  - `market_data.py` - Market data access

- **Database**: `migrations/001_add_polymarket_schema.sql`
  - Current schema is Polymarket-specific

## Objectives

### 1. Design Data Source Abstraction Layer

Create a framework that abstracts data sources and makes them interchangeable:

**Deliverables:**
- [ ] **Data Source Interface**: `src/polytrader/data/sources/base.py`
  - Abstract base class for all data sources
  - Common interface: `fetch()`, `validate()`, `normalize()`
  - Support for different data types (time-series, events, sentiment)

- [ ] **Data Source Registry**: `src/polytrader/data/sources/registry.py`
  - Register and discover data sources
  - Source metadata (name, type, update frequency, etc.)
  - Source health/availability tracking

- [ ] **Data Normalization**: `src/polytrader/data/sources/normalizer.py`
  - Normalize data from different sources to common format
  - Handle different timezones, frequencies, units
  - Data quality checks

**Design Pattern**: Use **Strategy Pattern** + **Adapter Pattern**
- Each data source implements `DataSource` interface
- Adapters convert source-specific data to common format
- Strategies can request data without knowing the source

### 2. Implement Example Data Sources

Build 2-3 example integrations to validate the framework:

**Priority 1: Stock Market Data** (Most useful for correlation analysis)
- [ ] **Yahoo Finance Integration**: `src/polytrader/data/sources/yahoo_finance.py`
  - Fetch stock prices, volumes
  - Support multiple symbols
  - Historical data
  - **Library**: `yfinance` (recommended) or `pandas_datareader`

- [ ] **Database Schema Extension**: Add tables for stock data
  - `stock_prices` table (similar to `ohlcv_bars`)
  - `stock_symbols` table
  - **File**: `migrations/006_add_alternative_data_schema.sql`

**Priority 2: Weather Data** (Useful for weather-dependent markets)
- [ ] **OpenWeatherMap Integration**: `src/polytrader/data/sources/weather.py`
  - Fetch current weather, forecasts
  - Historical weather data
  - Location-based queries
  - **Library**: `pyowm` or direct API calls

- [ ] **Database Schema**: Add `weather_data` table
  - Location, timestamp, temperature, conditions, etc.

**Priority 3: Kalshi API** (Alternative prediction market - if API available)
- [ ] **Kalshi Integration**: `src/polytrader/data/sources/kalshi.py`
  - Market discovery
  - Price data
  - Cross-market comparison

**Note**: Start with **Yahoo Finance** as it's free, well-documented, and useful for correlation analysis.

### 3. Data Aggregation Framework

Create tools to combine data from multiple sources:

**Deliverables:**
- [ ] **Data Aggregator**: `src/polytrader/data/aggregation/aggregator.py`
  - Combine data from multiple sources
  - Time alignment (align data by timestamp)
  - Handle missing data
  - Correlation analysis

- [ ] **Data Enrichment**: `src/polytrader/data/aggregation/enricher.py`
  - Enrich Polymarket data with alternative data
  - Add derived features (correlations, trends)
  - Feature engineering

- [ ] **Data Cache**: `src/polytrader/data/aggregation/cache.py`
  - Cache frequently accessed data
  - Reduce API calls
  - TTL-based expiration

### 4. Strategy Integration

Make alternative data accessible to strategies:

**Deliverables:**
- [ ] **Enhanced Market Data**: Extend `strategy_context.py` or create `enhanced_market_data.py`
  - Provide alternative data to strategies
  - Abstract data source complexity
  - **File**: `src/polytrader/signals/polymarket/strategies/enhanced_market_data.py`

- [ ] **Data Access API**: Simple API for strategies to request data
  ```python
  # Example usage in strategy
  stock_data = context.get_alternative_data("yahoo_finance", symbol="AAPL")
  weather_data = context.get_alternative_data("weather", location="New York")
  ```

- [ ] **Example Strategy**: Create strategy that uses alternative data
  - **File**: `src/polytrader/signals/polymarket/strategies/examples/correlation_strategy.py`
  - Uses stock market data to predict Polymarket movements
  - Demonstrates framework usage

### 5. Data Source Management

Build tools to manage data sources:

**Deliverables:**
- [ ] **Data Source Configuration**: Add to `Settings` class
  - API keys for different sources
  - Source enable/disable flags
  - Update frequencies
  - **File**: Extend `src/polytrader/core/config.py`

- [ ] **Data Source Health Monitoring**: `src/polytrader/data/sources/health.py`
  - Check source availability
  - Monitor API rate limits
  - Alert on failures

- [ ] **Data Source Documentation**: `docs/ALTERNATIVE_DATA_SOURCES.md`
  - How to add new data sources
  - Available data sources
  - Usage examples

### 6. Database Schema Extensions

Extend database to support alternative data:

**Deliverables:**
- [ ] **Migration Script**: `migrations/006_add_alternative_data_schema.sql`
  - Tables for stock prices, weather data, etc.
  - Generic `alternative_data` table (JSONB for flexibility)
  - Indexes for time-series queries
  - Foreign keys to markets (for correlation)

- [ ] **Repository Extensions**: `src/polytrader/data/storage/repositories.py`
  - `AlternativeDataRepository` - Generic repository
  - Source-specific repositories if needed

## Technical Requirements

### Data Source Interface Design

```python
from abc import ABC, abstractmethod
from typing import Any, Optional
from datetime import datetime

class DataSource(ABC):
    """Abstract base class for all data sources."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Data source name."""
        pass
    
    @property
    @abstractmethod
    def data_type(self) -> str:
        """Data type: 'time_series', 'event', 'sentiment', etc."""
        pass
    
    @abstractmethod
    def fetch(
        self,
        symbol: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        **kwargs
    ) -> dict[str, Any]:
        """Fetch data from source.
        
        Args:
            symbol: Symbol/identifier for data
            start_date: Start date for time-series data
            end_date: End date for time-series data
            **kwargs: Source-specific parameters
            
        Returns:
            Normalized data dictionary
        """
        pass
    
    @abstractmethod
    def validate(self, data: dict[str, Any]) -> bool:
        """Validate data quality.
        
        Args:
            data: Data to validate
            
        Returns:
            True if data is valid
        """
        pass
    
    def normalize(self, data: dict[str, Any]) -> dict[str, Any]:
        """Normalize data to common format.
        
        Args:
            data: Raw data from source
            
        Returns:
            Normalized data
        """
        # Default implementation, can be overridden
        return data
```

### Data Normalization Format

Define common data formats:

**Time-Series Data**:
```python
{
    "timestamp": datetime,
    "value": float,
    "metadata": {...}  # Source-specific
}
```

**OHLCV Data** (for price data):
```python
{
    "timestamp": datetime,
    "open": float,
    "high": float,
    "low": float,
    "close": float,
    "volume": float
}
```

**Event Data**:
```python
{
    "timestamp": datetime,
    "event_type": str,
    "description": str,
    "metadata": {...}
}
```

### Integration Points

1. **Strategy Framework**: Strategies should be able to request alternative data
2. **Data Ingestion**: Alternative data should be ingested and stored
3. **Database**: Alternative data should be queryable
4. **Orchestration**: Alternative data ingestion should be scheduled

## Acceptance Criteria

### Phase 1: Framework Design (Week 1)
- [ ] Data source abstraction layer implemented
- [ ] Data source registry functional
- [ ] Normalization framework in place
- [ ] Documentation for adding new sources

### Phase 2: Example Implementation (Week 1)
- [ ] Yahoo Finance integration complete
- [ ] Database schema extended
- [ ] Data ingestion working
- [ ] Example strategy using alternative data

### Phase 3: Production Ready (Week 2)
- [ ] 2-3 data sources implemented
- [ ] Data aggregation framework complete
- [ ] Strategy integration working
- [ ] Health monitoring in place
- [ ] Documentation complete

## Testing Strategy

1. **Unit Tests**: Test data source interfaces, normalization
2. **Integration Tests**: Test data fetching, storage, retrieval
3. **Mock Tests**: Test with mock API responses
4. **Strategy Tests**: Test strategies using alternative data

## Dependencies

- Existing Polytrader data layer
- Database (PostgreSQL)
- External APIs (Yahoo Finance, Weather, etc.)
- Python libraries for data sources (yfinance, etc.)

## Success Metrics

- **Framework Flexibility**: Can add new data source in <2 hours
- **Data Quality**: 100% validation pass rate
- **Performance**: Data fetching <5 seconds per source
- **Strategy Integration**: Strategies can easily use alternative data

## Getting Started

1. **Review Existing Data Layer**:
   ```bash
   cat src/polytrader/data/polymarket/gamma_client.py
   cat src/polytrader/data/ingestion/market_discovery.py
   cat src/polytrader/data/storage/repositories.py
   ```

2. **Review Strategy Framework**:
   ```bash
   cat src/polytrader/signals/polymarket/strategies/base_strategy.py
   cat src/polytrader/signals/polymarket/strategies/strategy_context.py
   ```

3. **Design Framework**:
   - Define data source interface
   - Design normalization format
   - Plan database schema extensions

4. **Implement Example**:
   - Start with Yahoo Finance (simplest)
   - Validate framework design
   - Iterate based on learnings

## Questions to Answer

- What's the best abstraction for different data types? (time-series vs events vs sentiment)
- How to handle different update frequencies? (real-time vs daily vs on-demand)
- How to normalize different data formats? (prices, events, text)
- How to handle API rate limits across sources?
- What's the optimal database schema? (generic table vs source-specific tables)

## Example Implementation: Yahoo Finance

```python
# src/polytrader/data/sources/yahoo_finance.py
import yfinance as yf
from polytrader.data.sources.base import DataSource

class YahooFinanceSource(DataSource):
    """Yahoo Finance data source for stock market data."""
    
    @property
    def name(self) -> str:
        return "yahoo_finance"
    
    @property
    def data_type(self) -> str:
        return "time_series"
    
    def fetch(
        self,
        symbol: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        interval: str = "1h",
        **kwargs
    ) -> dict[str, Any]:
        """Fetch stock data from Yahoo Finance."""
        ticker = yf.Ticker(symbol)
        data = ticker.history(
            start=start_date,
            end=end_date,
            interval=interval
        )
        
        # Normalize to common format
        return self.normalize(data)
    
    def normalize(self, data: pd.DataFrame) -> dict[str, Any]:
        """Normalize Yahoo Finance data to common format."""
        # Convert to list of OHLCV records
        records = []
        for timestamp, row in data.iterrows():
            records.append({
                "timestamp": timestamp,
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": float(row["Volume"]),
            })
        return {"data": records, "symbol": data.attrs.get("symbol")}
```

## Notes

- **Start Simple**: Begin with one data source (Yahoo Finance), validate framework
- **Design for Extension**: Make it easy to add new sources later
- **Handle Failures**: Data sources will fail - design for resilience
- **Cache Aggressively**: Reduce API calls, improve performance
- **Document Well**: Other agents need to understand how to add sources

---

**Remember**: You are building a **flexible, extensible framework** that makes it easy to integrate new data sources. Focus on **good abstractions** and **clear interfaces** rather than implementing many sources initially. Quality of framework > quantity of sources.
