-- Migration: Add indicator_values table for pre-calculated technical indicators
-- Purpose: Store technical indicators to avoid repeated computation during backtesting
-- Date: 2026-01-27

-- ============================================================================
-- 1. CREATE INDICATOR VALUES TABLE
-- ============================================================================

CREATE TABLE IF NOT EXISTS indicator_values (
    id BIGSERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    
    -- Momentum Indicators
    rsi_14 DECIMAL(10,4),              -- Relative Strength Index (14 period)
    rsi_7 DECIMAL(10,4),               -- RSI (7 period) for faster signals
    macd DECIMAL(12,8),                -- MACD line
    macd_signal DECIMAL(12,8),         -- MACD signal line (9 EMA of MACD)
    macd_histogram DECIMAL(12,8),      -- MACD histogram
    stoch_k DECIMAL(10,4),             -- Stochastic %K
    stoch_d DECIMAL(10,4),             -- Stochastic %D (signal)
    
    -- Trend Indicators
    sma_20 DECIMAL(12,8),              -- Simple Moving Average (20)
    sma_50 DECIMAL(12,8),              -- SMA (50)
    sma_200 DECIMAL(12,8),             -- SMA (200)
    ema_12 DECIMAL(12,8),              -- Exponential Moving Average (12)
    ema_26 DECIMAL(12,8),              -- EMA (26)
    ema_50 DECIMAL(12,8),              -- EMA (50)
    adx_14 DECIMAL(10,4),              -- Average Directional Index
    plus_di DECIMAL(10,4),             -- +DI (Directional Indicator)
    minus_di DECIMAL(10,4),            -- -DI
    
    -- Volatility Indicators
    bollinger_upper DECIMAL(12,8),     -- Bollinger Band Upper
    bollinger_middle DECIMAL(12,8),    -- Bollinger Band Middle (SMA20)
    bollinger_lower DECIMAL(12,8),     -- Bollinger Band Lower
    bollinger_width DECIMAL(10,6),     -- Bollinger Band Width
    atr_14 DECIMAL(12,8),              -- Average True Range (14)
    atr_7 DECIMAL(12,8),               -- ATR (7) for faster signals
    volatility_20 DECIMAL(10,6),       -- 20-period realized volatility
    
    -- Volume Indicators
    obv DECIMAL(18,2),                 -- On-Balance Volume
    volume_sma_20 DECIMAL(18,2),       -- Volume SMA (20)
    volume_ratio DECIMAL(10,4),        -- Current volume / SMA volume
    vwap DECIMAL(12,8),                -- Volume Weighted Average Price
    
    -- Price Action
    price_change_pct DECIMAL(10,6),    -- % change from previous bar
    high_low_range DECIMAL(10,6),      -- High-Low range as % of close
    close_position DECIMAL(10,6),      -- Position of close in high-low range (0-1)
    
    -- Timestamps
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- Constraints
    CONSTRAINT uq_indicator_values_market_outcome_timestamp_timeframe 
        UNIQUE (market_id, outcome_id, timeframe, timestamp)
);

-- ============================================================================
-- 2. CREATE INDEXES FOR PERFORMANCE
-- ============================================================================

-- Primary lookup index (market + outcome + timeframe + time range)
CREATE INDEX IF NOT EXISTS idx_indicator_values_lookup 
ON indicator_values (market_id, outcome_id, timeframe, timestamp DESC);

-- BRIN index for time-series queries
CREATE INDEX IF NOT EXISTS idx_indicator_values_timestamp_brin 
ON indicator_values USING BRIN (timestamp);

-- Index for finding overbought/oversold (RSI based queries)
CREATE INDEX IF NOT EXISTS idx_indicator_values_rsi 
ON indicator_values (rsi_14) 
WHERE rsi_14 IS NOT NULL;

-- Index for trend analysis (ADX queries)
CREATE INDEX IF NOT EXISTS idx_indicator_values_adx 
ON indicator_values (adx_14) 
WHERE adx_14 IS NOT NULL;

-- Index for volatility analysis
CREATE INDEX IF NOT EXISTS idx_indicator_values_atr 
ON indicator_values (market_id, atr_14) 
WHERE atr_14 IS NOT NULL;

-- ============================================================================
-- 3. CREATE HYPERTABLE IF TIMESCALEDB IS AVAILABLE
-- ============================================================================

DO $$
BEGIN
    -- Check if TimescaleDB extension is available
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb') THEN
        -- Convert to hypertable for time-series optimization
        PERFORM create_hypertable(
            'indicator_values',
            'timestamp',
            chunk_time_interval => INTERVAL '7 days',
            if_not_exists => TRUE
        );
        RAISE NOTICE 'Created TimescaleDB hypertable for indicator_values';
    ELSE
        RAISE NOTICE 'TimescaleDB not available, using regular table';
    END IF;
EXCEPTION
    WHEN OTHERS THEN
        RAISE NOTICE 'Could not create hypertable (may already exist): %', SQLERRM;
END $$;

-- ============================================================================
-- 4. ADD COMMENT FOR DOCUMENTATION
-- ============================================================================

COMMENT ON TABLE indicator_values IS 
'Pre-calculated technical indicators for efficient backtesting. 
Indicators are computed incrementally as new OHLCV bars arrive.
Use market_id + outcome_id + timeframe + timestamp for lookups.';

COMMENT ON COLUMN indicator_values.rsi_14 IS 'Relative Strength Index (14 period), range 0-100';
COMMENT ON COLUMN indicator_values.macd IS 'MACD line = EMA(12) - EMA(26)';
COMMENT ON COLUMN indicator_values.bollinger_width IS 'Bollinger Band width = (upper - lower) / middle';
COMMENT ON COLUMN indicator_values.close_position IS 'Position of close in high-low range, 0=low, 1=high';
