-- Migration: Extend existing tables for Polymarket support
-- Description: Adds market_id and outcome_id columns to existing tables while maintaining backward compatibility
-- Date: 2024-01-16

-- Note: These ALTER TABLE statements assume the base tables already exist
-- If tables don't exist yet, they should be created first with both symbol and market_id/outcome_id columns

-- Extend ohlcv_bars table (if it exists)
-- If table doesn't exist, create it with both symbol and market_id/outcome_id columns
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'ohlcv_bars') THEN
        -- Table exists, add new columns
        ALTER TABLE ohlcv_bars 
            ADD COLUMN IF NOT EXISTS market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE;
        
        -- Create indexes
        CREATE INDEX IF NOT EXISTS idx_ohlcv_bars_market_outcome ON ohlcv_bars(market_id, outcome_id);
    ELSE
        -- Table doesn't exist, create it with all columns
        CREATE TABLE ohlcv_bars (
            id SERIAL PRIMARY KEY,
            symbol VARCHAR(255),  -- Legacy: for traditional trading
            market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            timestamp TIMESTAMP NOT NULL,
            timeframe VARCHAR(50) NOT NULL,
            open DECIMAL(20, 8) NOT NULL,
            high DECIMAL(20, 8) NOT NULL,
            low DECIMAL(20, 8) NOT NULL,
            close DECIMAL(20, 8) NOT NULL,
            volume DECIMAL(20, 8) NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT NOW(),
            CONSTRAINT check_identifier CHECK (
                (symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR
                (symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)
            )
        );
        
        CREATE INDEX idx_ohlcv_bars_symbol ON ohlcv_bars(symbol);
        CREATE INDEX idx_ohlcv_bars_market_outcome ON ohlcv_bars(market_id, outcome_id);
        CREATE INDEX idx_ohlcv_bars_timestamp ON ohlcv_bars(timestamp);
    END IF;
END $$;

-- Extend orders table
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'orders') THEN
        ALTER TABLE orders
            ADD COLUMN IF NOT EXISTS market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE;
        
        CREATE INDEX IF NOT EXISTS idx_orders_market_outcome ON orders(market_id, outcome_id);
    ELSE
        CREATE TABLE orders (
            id VARCHAR(255) PRIMARY KEY,
            symbol VARCHAR(255),  -- Legacy
            market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            side VARCHAR(10) NOT NULL,  -- 'BUY' or 'SELL'
            order_type VARCHAR(20) NOT NULL,
            quantity DECIMAL(20, 8) NOT NULL,
            price DECIMAL(20, 8),
            status VARCHAR(50) NOT NULL DEFAULT 'PENDING',
            created_at TIMESTAMP DEFAULT NOW(),
            filled_quantity DECIMAL(20, 8) DEFAULT 0,
            filled_price DECIMAL(20, 8),
            broker_order_id VARCHAR(255),
            error_message TEXT,
            CONSTRAINT check_order_identifier CHECK (
                (symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR
                (symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)
            )
        );
        
        CREATE INDEX idx_orders_symbol ON orders(symbol);
        CREATE INDEX idx_orders_market_outcome ON orders(market_id, outcome_id);
        CREATE INDEX idx_orders_status ON orders(status);
    END IF;
END $$;

-- Extend positions table
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'positions') THEN
        ALTER TABLE positions
            ADD COLUMN IF NOT EXISTS market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_token_quantity DECIMAL(20, 8);
        
        CREATE INDEX IF NOT EXISTS idx_positions_market_outcome ON positions(market_id, outcome_id);
    ELSE
        CREATE TABLE positions (
            id SERIAL PRIMARY KEY,
            symbol VARCHAR(255),  -- Legacy
            market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            quantity DECIMAL(20, 8) DEFAULT 0,
            outcome_token_quantity DECIMAL(20, 8),  -- For Polymarket
            entry_price DECIMAL(20, 8),
            current_price DECIMAL(20, 8),
            updated_at TIMESTAMP DEFAULT NOW(),
            CONSTRAINT check_position_identifier CHECK (
                (symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR
                (symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)
            )
        );
        
        CREATE INDEX idx_positions_symbol ON positions(symbol);
        CREATE INDEX idx_positions_market_outcome ON positions(market_id, outcome_id);
    END IF;
END $$;

-- Extend trades table
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'trades') THEN
        ALTER TABLE trades
            ADD COLUMN IF NOT EXISTS market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE;
        
        CREATE INDEX IF NOT EXISTS idx_trades_market_outcome ON trades(market_id, outcome_id);
    ELSE
        CREATE TABLE trades (
            id VARCHAR(255) PRIMARY KEY,
            order_id VARCHAR(255) NOT NULL,
            symbol VARCHAR(255),  -- Legacy
            market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            side VARCHAR(10) NOT NULL,
            quantity DECIMAL(20, 8) NOT NULL,
            price DECIMAL(20, 8) NOT NULL,
            fee DECIMAL(20, 8) DEFAULT 0,
            timestamp TIMESTAMP DEFAULT NOW(),
            broker_trade_id VARCHAR(255),
            CONSTRAINT check_trade_identifier CHECK (
                (symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR
                (symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)
            )
        );
        
        CREATE INDEX idx_trades_symbol ON trades(symbol);
        CREATE INDEX idx_trades_market_outcome ON trades(market_id, outcome_id);
        CREATE INDEX idx_trades_timestamp ON trades(timestamp);
    END IF;
END $$;

-- Extend signals table (if it exists)
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'signals') THEN
        ALTER TABLE signals
            ADD COLUMN IF NOT EXISTS market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            ADD COLUMN IF NOT EXISTS outcome_direction VARCHAR(50);
        
        CREATE INDEX IF NOT EXISTS idx_signals_market_outcome ON signals(market_id, outcome_id);
    ELSE
        CREATE TABLE signals (
            id SERIAL PRIMARY KEY,
            symbol VARCHAR(255),  -- Legacy
            market_id VARCHAR(255) REFERENCES markets(id) ON DELETE CASCADE,
            outcome_id VARCHAR(255) REFERENCES outcomes(id) ON DELETE CASCADE,
            outcome_direction VARCHAR(50),  -- For Polymarket
            direction INTEGER NOT NULL,  -- 1 (LONG), -1 (SHORT), 0 (NEUTRAL)
            strength DECIMAL(3, 2) NOT NULL,  -- 0.00 to 1.00
            timestamp TIMESTAMP DEFAULT NOW(),
            source VARCHAR(255),
            metadata JSONB,
            CONSTRAINT check_signal_identifier CHECK (
                (symbol IS NOT NULL AND market_id IS NULL AND outcome_id IS NULL) OR
                (symbol IS NULL AND market_id IS NOT NULL AND outcome_id IS NOT NULL)
            )
        );
        
        CREATE INDEX idx_signals_symbol ON signals(symbol);
        CREATE INDEX idx_signals_market_outcome ON signals(market_id, outcome_id);
        CREATE INDEX idx_signals_timestamp ON signals(timestamp);
    END IF;
END $$;
