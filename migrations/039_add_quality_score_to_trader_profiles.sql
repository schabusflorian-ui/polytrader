-- Add quality_score column to trader_profiles table
ALTER TABLE trader_profiles 
ADD COLUMN IF NOT EXISTS quality_score NUMERIC(3, 2);

-- Add index for quality_score for faster queries
CREATE INDEX IF NOT EXISTS idx_trader_profiles_quality_score 
ON trader_profiles(quality_score);

-- Add check constraint
ALTER TABLE trader_profiles
ADD CONSTRAINT IF NOT EXISTS check_quality_score
CHECK (quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 1));
