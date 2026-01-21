"""
Agent 5 Phase 1 - Production Configuration

Use this configuration for live trading deployment.
"""

# Production configuration
PRODUCTION_CONFIG = {
    # Agent identification
    "agent_name": "agent_05_enhanced",
    "version": "2.0.0",
    "deployment_stage": "canary",  # shadow, canary, production
    
    # Phase 1 feature flags
    "enable_smart_money": True,      # Smart money validation
    "enable_quality_filter": True,   # Market quality filtering
    "enable_ensemble": True,          # Ensemble combination
    "enable_calibration": True,       # Confidence calibration
    
    # Capital allocation (adjust per deployment stage)
    "capital_allocation": 0.10,      # Start with 10% (canary)
    "max_position_size": 0.10,       # Max 10% per position
    "max_positions": 3,               # Max 3 concurrent positions
    
    # Market quality thresholds (strict for production)
    "min_quality_score": 0.5,        # Only GOOD+ markets (0.6+)
    "min_volume_24h": 2000,          # $2K minimum daily volume
    "max_spread_bps": 150,           # Max 1.5% spread
    "min_traders_24h": 10,           # At least 10 active traders
    
    # Smart money parameters
    "smart_money_lookback_hours": 24,
    "smart_money_agreement_threshold": 0.2,
    "smart_money_strong_threshold": 0.4,
    "smart_money_min_confidence": 0.3,
    
    # Ensemble parameters
    "ensemble_min_agreement": 0.5,     # Need 50%+ agreement
    "ensemble_strong_agreement": 0.8,  # 80%+ for boost
    
    # Calibration parameters
    "calibration_lookback_days": 30,
    "calibration_min_samples": 5,
    "calibration_buckets": 10,
    
    # Risk controls
    "stop_loss_pct": -0.08,          # -8% stop loss
    "take_profit_pct": 0.20,         # +20% take profit
    "trailing_stop_pct": 0.05,       # 5% trailing stop
    "max_hold_hours": 72,            # 3 days max hold
    "max_daily_drawdown": -0.05,     # -5% daily circuit breaker
    "max_total_drawdown": -0.15,     # -15% total circuit breaker
    
    # Operational settings
    "check_interval_seconds": 300,   # Check every 5 minutes
    "max_markets_to_scan": 50,       # Scan top 50 markets
    "enable_paper_trading": False,   # Set True for testing
    
    # Logging and monitoring
    "log_level": "INFO",
    "log_file": "logs/agent_05_phase1_production.log",
    "enable_alerts": True,
    "alert_email": "trading-ops@yourcompany.com",
    "enable_metrics": True,
    "metrics_file": "logs/agent_05_phase1_metrics.json",
    
    # Database
    "database_url": "sqlite:///polytrader.db",
    "db_pool_size": 5,
    "db_max_overflow": 10,
}

# Shadow mode configuration (Week 1)
SHADOW_CONFIG = {
    **PRODUCTION_CONFIG,
    "deployment_stage": "shadow",
    "capital_allocation": 0.0,       # No real capital
    "enable_paper_trading": True,    # Log only
}

# Canary configuration (Week 2)
CANARY_CONFIG = {
    **PRODUCTION_CONFIG,
    "deployment_stage": "canary",
    "capital_allocation": 0.10,      # 10% capital
    "max_positions": 3,               # Conservative
}

# Full production configuration (Week 3+)
FULL_PRODUCTION_CONFIG = {
    **PRODUCTION_CONFIG,
    "deployment_stage": "production",
    "capital_allocation": 1.0,       # 100% capital
    "max_position_size": 0.15,       # Up to 15% per position
    "max_positions": 5,               # Up to 5 positions
}

# Performance targets
PERFORMANCE_TARGETS = {
    "sharpe_ratio": {
        "min": 2.0,      # Minimum acceptable
        "target": 2.7,   # Target
        "excellent": 3.0, # Excellent
    },
    "win_rate": {
        "min": 0.57,     # Minimum acceptable
        "target": 0.61,  # Target
        "excellent": 0.63, # Excellent
    },
    "max_drawdown": {
        "max": -0.15,    # Maximum acceptable
        "target": -0.12, # Target
        "excellent": -0.10, # Excellent
    },
    "min_trades_for_validation": 20,
}

# Alert thresholds
ALERT_THRESHOLDS = {
    "critical": {
        "sharpe_below": 1.5,
        "win_rate_below": 0.55,
        "drawdown_above": -0.15,
        "error_rate_above": 0.05,
    },
    "warning": {
        "sharpe_below": 2.0,
        "win_rate_below": 0.57,
        "drawdown_above": -0.12,
        "error_rate_above": 0.02,
    },
}
