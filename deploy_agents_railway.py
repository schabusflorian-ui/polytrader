#!/usr/bin/env python3
"""
Deploy all 11 agents directly to Railway database.
Run: railway run -s data-collection python deploy_agents_railway.py
"""
import os
import sys

def main():
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print("ERROR: DATABASE_URL not set")
        return 1

    # Handle Railway's postgres:// vs postgresql://
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)

    print("=" * 70)
    print("  DEPLOYING 11 AGENTS TO RAILWAY DATABASE")
    print("=" * 70)
    print()

    try:
        import psycopg2

        conn = psycopg2.connect(database_url)
        cur = conn.cursor()

        agents = [
            ('agent_01', ['value_based_market_selection', 'clear_win_detection'],
             '{"QUIET": ["value_based_market_selection", "clear_win_detection"], "HIGH_VOLATILITY": ["clear_win_detection"], "MEAN_REVERTING": ["value_based_market_selection"]}'),
            ('agent_02', ['sentiment_mean_reversion_enhanced', 'contrarian_enhanced', 'whale_following_enhanced'],
             '{"QUIET": ["sentiment_mean_reversion_enhanced"], "HIGH_VOLATILITY": ["contrarian_enhanced"], "TRENDING": ["whale_following_enhanced"]}'),
            ('agent_03', ['statistical_arbitrage_strategy', 'correlation_arbitrage_strategy'],
             '{"QUIET": ["statistical_arbitrage_strategy", "correlation_arbitrage_strategy"], "HIGH_VOLATILITY": ["statistical_arbitrage_strategy"], "TRENDING": ["correlation_arbitrage_strategy"], "MEAN_REVERTING": ["statistical_arbitrage_strategy"]}'),
            ('agent_04', ['information_asymmetry_strategy', 'whale_following_strategy', 'information_flow_strategy'],
             '{"QUIET": ["information_flow_strategy"], "HIGH_VOLATILITY": ["information_asymmetry_strategy"], "TRENDING": ["whale_following_strategy"], "MEAN_REVERTING": ["information_flow_strategy"]}'),
            ('agent_05', ['temporal_pattern_strategy', 'optimal_timing_strategy'],
             '{"QUIET": ["temporal_pattern_strategy"], "HIGH_VOLATILITY": ["optimal_timing_strategy"], "TRENDING": ["optimal_timing_strategy"], "MEAN_REVERTING": ["temporal_pattern_strategy"]}'),
            ('agent_06', ['orderflow_strategy', 'spread_capture_strategy', 'liquidity_farming_strategy'],
             '{"HIGH_VOLATILITY": ["orderflow_strategy"], "QUIET": ["spread_capture_strategy", "liquidity_farming_strategy"], "TRENDING": ["orderflow_strategy"], "MEAN_REVERTING": ["spread_capture_strategy"]}'),
            ('agent_07', ['market_efficiency_strategy'],
             '{"QUIET": ["market_efficiency_strategy"], "HIGH_VOLATILITY": ["market_efficiency_strategy"], "TRENDING": ["market_efficiency_strategy"], "MEAN_REVERTING": ["market_efficiency_strategy"]}'),
            ('agent_08', ['time_decay_value_strategy', 'tail_risk_strategy'],
             '{"QUIET": ["time_decay_value_strategy"], "HIGH_VOLATILITY": ["tail_risk_strategy"], "TRENDING": ["time_decay_value_strategy"], "MEAN_REVERTING": ["time_decay_value_strategy"]}'),
            ('agent_09', ['systematic_risk_parity_strategy', 'regime_adaptive_systematic_strategy'],
             '{"QUIET": ["systematic_risk_parity_strategy"], "HIGH_VOLATILITY": ["regime_adaptive_systematic_strategy"], "TRENDING": ["systematic_risk_parity_strategy"], "MEAN_REVERTING": ["systematic_risk_parity_strategy"]}'),
            ('agent_10', ['technical_pattern_strategy'],
             '{"QUIET": ["technical_pattern_strategy"], "HIGH_VOLATILITY": ["technical_pattern_strategy"], "TRENDING": ["technical_pattern_strategy"], "MEAN_REVERTING": ["technical_pattern_strategy"]}'),
            ('agent_15', ['imbalance_reversion_strategy', 'informed_flow_strategy'],
             '{"HIGH_VOLATILITY": ["informed_flow_strategy"], "QUIET": ["imbalance_reversion_strategy"], "TRENDING": ["informed_flow_strategy"], "MEAN_REVERTING": ["imbalance_reversion_strategy"]}'),
        ]

        deployed = 0
        for agent_name, strategies, regime_map in agents:
            print(f"Deploying {agent_name}...", end=" ", flush=True)

            cur.execute("""
                INSERT INTO agent_deployment_state (
                    agent_name, agent_version, deployment_mode, lifecycle_stage,
                    active_strategy_names, current_regime, regime_strategy_map,
                    allocated_capital, initial_capital,
                    max_drawdown_trigger, current_drawdown_pct,
                    created_at, updated_at
                ) VALUES (
                    %s, '1.0.0', 'paper', 'PAPER',
                    %s, 'QUIET', %s::jsonb,
                    10000, 10000,
                    20.0, 0.0,
                    NOW(), NOW()
                ) ON CONFLICT (agent_name) DO UPDATE SET
                    active_strategy_names = EXCLUDED.active_strategy_names,
                    regime_strategy_map = EXCLUDED.regime_strategy_map,
                    lifecycle_stage = EXCLUDED.lifecycle_stage,
                    deployment_mode = EXCLUDED.deployment_mode,
                    updated_at = NOW()
            """, (agent_name, strategies, regime_map))

            print("✅")
            deployed += 1

        conn.commit()

        print()
        print("=" * 70)
        print(f"✅ Successfully deployed {deployed} agents!")
        print("=" * 70)
        print()

        # Verify
        print("Verifying deployment...")
        cur.execute("""
            SELECT agent_name, lifecycle_stage, array_length(active_strategy_names, 1) as strategies
            FROM agent_deployment_state
            ORDER BY agent_name
        """)

        results = cur.fetchall()
        print(f"\nFound {len(results)} agents in database:\n")
        for row in results:
            print(f"  {row[0]}: {row[1]}, {row[2]} strategies")

        cur.close()
        conn.close()

        return 0

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())
