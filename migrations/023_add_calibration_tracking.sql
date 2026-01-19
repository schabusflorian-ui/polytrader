-- Migration 023: Add Probability Calibration Tracking
-- 
-- Jim Simons: "No model goes live until it passes calibration tests. Brier score < 0.15."
-- 
-- Tracks probability calibration metrics for all strategies to ensure predictions are accurate.

CREATE TABLE IF NOT EXISTS strategy_calibration (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(100) NOT NULL,
    calculation_date DATE NOT NULL,
    brier_score NUMERIC CHECK (brier_score >= 0 AND brier_score <= 1),
    log_score NUMERIC,
    expected_calibration_error NUMERIC CHECK (expected_calibration_error >= 0 AND expected_calibration_error <= 1),
    n_predictions INT NOT NULL CHECK (n_predictions > 0),
    n_bins INT DEFAULT 10,
    calibration_curve JSONB,  -- Stores {predicted: [...], actual: [...]} for plotting
    is_well_calibrated BOOLEAN,  -- True if Brier < 0.15 and ECE < 0.05
    simons_approved BOOLEAN,  -- True if passes all Simons criteria
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(strategy_name, calculation_date)
);

-- Indexes for calibration analysis
CREATE INDEX IF NOT EXISTS idx_calibration_strategy ON strategy_calibration(strategy_name, calculation_date DESC);
CREATE INDEX IF NOT EXISTS idx_calibration_date ON strategy_calibration(calculation_date DESC);
CREATE INDEX IF NOT EXISTS idx_calibration_well_calibrated ON strategy_calibration(is_well_calibrated, calculation_date DESC);

-- Partial index for recent calibration (last 90 days)
-- Note: Removed WHERE clause with NOW() as it's not IMMUTABLE
-- CREATE INDEX IF NOT EXISTS idx_calibration_recent ON strategy_calibration(calculation_date DESC);

-- Table for storing individual predictions (for calibration calculation)
CREATE TABLE IF NOT EXISTS strategy_predictions (
    id SERIAL PRIMARY KEY,
    strategy_name VARCHAR(100) NOT NULL,
    market_id VARCHAR(255) NOT NULL,
    outcome_id VARCHAR(255),
    predicted_probability NUMERIC NOT NULL CHECK (predicted_probability >= 0 AND predicted_probability <= 1),
    actual_outcome BOOLEAN,  -- NULL if not yet resolved
    prediction_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolution_timestamp TIMESTAMPTZ,
    category VARCHAR(100),
    FOREIGN KEY (market_id) REFERENCES markets(id) ON DELETE CASCADE
);

-- Indexes for predictions
CREATE INDEX IF NOT EXISTS idx_predictions_strategy ON strategy_predictions(strategy_name, prediction_timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_predictions_market ON strategy_predictions(market_id);
CREATE INDEX IF NOT EXISTS idx_predictions_resolved ON strategy_predictions(actual_outcome) 
    WHERE actual_outcome IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_predictions_pending ON strategy_predictions(prediction_timestamp DESC) 
    WHERE actual_outcome IS NULL;

-- Composite index for calibration calculation
CREATE INDEX IF NOT EXISTS idx_predictions_for_calibration ON strategy_predictions(
    strategy_name, 
    resolution_timestamp DESC, 
    actual_outcome
) WHERE actual_outcome IS NOT NULL;

COMMENT ON TABLE strategy_calibration IS 'Tracks probability calibration metrics (Jim Simons methodology)';
COMMENT ON COLUMN strategy_calibration.brier_score IS 'Mean squared error of predictions (0 = perfect, < 0.15 = good)';
COMMENT ON COLUMN strategy_calibration.expected_calibration_error IS 'ECE: Calibration quality (0 = perfect, < 0.05 = good)';
COMMENT ON COLUMN strategy_calibration.simons_approved IS 'True if Brier < 0.15 and ECE < 0.05';
COMMENT ON TABLE strategy_predictions IS 'Individual strategy predictions for calibration analysis';
