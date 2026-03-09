-- Migration 096: Add weather_ensemble_forecasts table
-- Stores NWP ensemble forecast data (GFS + ECMWF IFS) for weather trading strategy.
-- Each row = one model run's forecast for one market/station/date.

CREATE TABLE IF NOT EXISTS weather_ensemble_forecasts (
    id BIGSERIAL PRIMARY KEY,
    market_id TEXT NOT NULL,
    station_id TEXT NOT NULL,
    model TEXT NOT NULL,                    -- 'gfs', 'ecmwf_ifs'
    init_time TIMESTAMPTZ NOT NULL,         -- Model initialization time (e.g. 00Z, 06Z, 12Z, 18Z)
    valid_time TIMESTAMPTZ NOT NULL,        -- Target forecast valid time (daytime period)
    forecast_date DATE NOT NULL,            -- Target date for daily max temperature
    temperature_mean_f REAL NOT NULL,       -- Ensemble mean daily max in Fahrenheit
    temperature_std_f REAL NOT NULL,        -- Ensemble std dev in Fahrenheit
    temperature_members_f REAL[] NOT NULL,  -- Per-member daily max values in Fahrenheit
    bucket_probabilities JSONB NOT NULL,    -- {"70-74": 0.35, "75-79": 0.42, ...}
    member_count INTEGER NOT NULL,
    fetch_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(market_id, model, init_time)
);

-- Primary lookup: latest forecast for a market
CREATE INDEX IF NOT EXISTS idx_weather_ensemble_market_time
    ON weather_ensemble_forecasts(market_id, init_time DESC);

-- Lookup by station and date (for cross-market queries)
CREATE INDEX IF NOT EXISTS idx_weather_ensemble_station_date
    ON weather_ensemble_forecasts(station_id, forecast_date, model);
