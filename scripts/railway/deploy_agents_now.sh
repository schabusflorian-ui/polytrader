#!/bin/bash
# Deploy all 11 agents to Railway database NOW
# This bypasses the migration system and directly inserts agents

echo "================================================================"
echo "  DEPLOYING 11 AGENTS TO RAILWAY DATABASE"
echo "================================================================"
echo ""
echo "This will deploy all agents directly via psql..."
echo ""

# Use Railway shell to execute SQL from within the service
railway run -s data-collection -- sh -c '
echo "Deploying agents to database..."

psql "$DATABASE_URL" << EOF
-- Agent 01
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_01'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''value_based_market_selection'\'', '\''clear_win_detection'\''], '\''QUIET'\'', '\''{"QUIET": ["value_based_market_selection", "clear_win_detection"], "HIGH_VOLATILITY": ["clear_win_detection"], "MEAN_REVERTING": ["value_based_market_selection"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 02
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_02'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''sentiment_mean_reversion_enhanced'\'', '\''contrarian_enhanced'\'', '\''whale_following_enhanced'\''], '\''QUIET'\'', '\''{"QUIET": ["sentiment_mean_reversion_enhanced"], "HIGH_VOLATILITY": ["contrarian_enhanced"], "TRENDING": ["whale_following_enhanced"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 03
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_03'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''statistical_arbitrage_strategy'\'', '\''correlation_arbitrage_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["statistical_arbitrage_strategy", "correlation_arbitrage_strategy"], "HIGH_VOLATILITY": ["statistical_arbitrage_strategy"], "TRENDING": ["correlation_arbitrage_strategy"], "MEAN_REVERTING": ["statistical_arbitrage_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 04
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_04'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''information_asymmetry_strategy'\'', '\''whale_following_strategy'\'', '\''information_flow_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["information_flow_strategy"], "HIGH_VOLATILITY": ["information_asymmetry_strategy"], "TRENDING": ["whale_following_strategy"], "MEAN_REVERTING": ["information_flow_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 05
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_05'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''temporal_pattern_strategy'\'', '\''optimal_timing_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["temporal_pattern_strategy"], "HIGH_VOLATILITY": ["optimal_timing_strategy"], "TRENDING": ["optimal_timing_strategy"], "MEAN_REVERTING": ["temporal_pattern_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 06
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_06'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''orderflow_strategy'\'', '\''spread_capture_strategy'\'', '\''liquidity_farming_strategy'\''], '\''QUIET'\'', '\''{"HIGH_VOLATILITY": ["orderflow_strategy"], "QUIET": ["spread_capture_strategy", "liquidity_farming_strategy"], "TRENDING": ["orderflow_strategy"], "MEAN_REVERTING": ["spread_capture_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 07
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_07'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''market_efficiency_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["market_efficiency_strategy"], "HIGH_VOLATILITY": ["market_efficiency_strategy"], "TRENDING": ["market_efficiency_strategy"], "MEAN_REVERTING": ["market_efficiency_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 08
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_08'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''time_decay_value_strategy'\'', '\''tail_risk_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["time_decay_value_strategy"], "HIGH_VOLATILITY": ["tail_risk_strategy"], "TRENDING": ["time_decay_value_strategy"], "MEAN_REVERTING": ["time_decay_value_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 09
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_09'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''systematic_risk_parity_strategy'\'', '\''regime_adaptive_systematic_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["systematic_risk_parity_strategy"], "HIGH_VOLATILITY": ["regime_adaptive_systematic_strategy"], "TRENDING": ["systematic_risk_parity_strategy"], "MEAN_REVERTING": ["systematic_risk_parity_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 10
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_10'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''technical_pattern_strategy'\''], '\''QUIET'\'', '\''{"QUIET": ["technical_pattern_strategy"], "HIGH_VOLATILITY": ["technical_pattern_strategy"], "TRENDING": ["technical_pattern_strategy"], "MEAN_REVERTING": ["technical_pattern_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Agent 15
INSERT INTO agent_deployment_state (agent_name, agent_version, deployment_mode, lifecycle_stage, active_strategy_names, current_regime, regime_strategy_map, allocated_capital, initial_capital, max_drawdown_trigger, current_drawdown_pct, created_at, updated_at) VALUES ('\''agent_15'\'', '\''1.0.0'\'', '\''paper'\'', '\''PAPER'\'', ARRAY['\''imbalance_reversion_strategy'\'', '\''informed_flow_strategy'\''], '\''QUIET'\'', '\''{"HIGH_VOLATILITY": ["informed_flow_strategy"], "QUIET": ["imbalance_reversion_strategy"], "TRENDING": ["informed_flow_strategy"], "MEAN_REVERTING": ["imbalance_reversion_strategy"]}'\''::jsonb, 10000, 10000, 20.0, 0.0, NOW(), NOW()) ON CONFLICT (agent_name) DO UPDATE SET active_strategy_names = EXCLUDED.active_strategy_names, regime_strategy_map = EXCLUDED.regime_strategy_map, lifecycle_stage = EXCLUDED.lifecycle_stage, deployment_mode = EXCLUDED.deployment_mode, updated_at = NOW();

-- Verify
SELECT agent_name, lifecycle_stage, array_length(active_strategy_names, 1) as strategies FROM agent_deployment_state ORDER BY agent_name;
EOF
'

echo ""
echo "================================================================"
echo "  DEPLOYMENT COMPLETE!"
echo "================================================================"
