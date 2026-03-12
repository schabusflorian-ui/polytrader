"""
Configuration management for polytrader.

Uses Pydantic Settings to load configuration from environment variables
with validation and sensible defaults for development.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from polytrader.core.exceptions import ConfigurationError

# Lazy import to avoid circular dependency with logging
def _get_logger():
    """Get logger instance (lazy import to avoid circular dependency)."""
    from polytrader.core.logging import get_logger
    return get_logger(__name__)


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    All settings can be overridden via environment variables.
    Use uppercase with underscores (e.g., DATABASE_URL, LOG_LEVEL).

    Example:
        ```python
        from polytrader.core.config import get_settings

        settings = get_settings()
        print(settings.database_url)
        ```
    """

    model_config = SettingsConfigDict(
        env_file=".env",  # Load from .env file if it exists
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # Ignore empty env vars
        case_sensitive=False,
        extra="ignore",  # Ignore extra env vars
    )

    def __init__(self, **kwargs):
        """Initialize settings with graceful .env file handling.
        
        If .env file cannot be accessed (e.g., in sandboxed environments),
        settings will fall back to environment variables and defaults.
        """
        try:
            super().__init__(**kwargs)
        except (PermissionError, OSError) as e:
            # If .env file access fails, create settings without it
            if ".env" in str(e) or "Operation not permitted" in str(e) or "Permission denied" in str(e):
                # Create a fallback settings instance without .env file
                fallback = _create_settings_without_env_file()
                # Update with any kwargs passed
                if kwargs:
                    # Create a new instance with kwargs but without .env
                    config_dict = dict(Settings.model_config)
                    config_dict.pop("env_file", None)
                    config_dict["env_file"] = None
                    
                    class SettingsWithoutEnvFile(Settings):
                        model_config = SettingsConfigDict(**config_dict)
                    
                    fallback = SettingsWithoutEnvFile(**kwargs)
                
                # Copy all attributes from fallback to self
                for key in self.model_fields.keys():
                    if hasattr(fallback, key):
                        object.__setattr__(self, key, getattr(fallback, key))
            else:
                # Re-raise if it's a different error
                raise

    # Database Configuration
    # SECURITY: No default - must be set via environment variable DATABASE_URL
    database_url: str = Field(
        default="",
        description="Database connection URL (required, set via DATABASE_URL env var)",
    )
    db_pool_recycle_seconds: int = Field(
        default=280,
        description="Recycle DB connections after this many seconds (reduces 'Connection reset by peer'). Use DB_POOL_RECYCLE_SECONDS env. Must be under Railway's ~5 min proxy timeout.",
    )

    # Broker API Configuration
    # Using SecretStr to prevent accidental logging of secrets
    broker_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="Broker API key (auto-redacted in logs)",
    )
    broker_api_secret: SecretStr = Field(
        default=SecretStr(""),
        description="Broker API secret (auto-redacted in logs)",
    )
    broker_api_passphrase: SecretStr = Field(
        default=SecretStr(""),
        description="Broker API passphrase (auto-redacted in logs)",
    )
    
    # Feature Flags — Agent Strategies
    weather_forecast_enabled: bool = Field(
        default=True,
        description="Enable Agent 23 weather forecast collector (polls Open-Meteo hourly, no API key required)",
    )

    # Alternative Data Configuration
    enable_news_feeds: bool = Field(
        default=False,
        description="Enable news feed collection",
    )
    news_api_key: Optional[SecretStr] = Field(
        default=None,
        description="NewsAPI.org API key (auto-redacted in logs)",
    )
    news_update_interval_minutes: int = Field(
        default=30,
        description="News collection interval in minutes",
    )
    
    enable_social_sentiment: bool = Field(
        default=False,
        description="Enable social sentiment collection",
    )
    reddit_client_id: Optional[SecretStr] = Field(
        default=None,
        description="Reddit API client ID (auto-redacted in logs)",
    )
    reddit_client_secret: Optional[SecretStr] = Field(
        default=None,
        description="Reddit API client secret (auto-redacted in logs)",
    )
    reddit_subreddits: list[str] = Field(
        default=["polymarket", "politics"],
        description="Subreddits to monitor",
    )
    sentiment_update_interval_minutes: int = Field(
        default=60,
        description="Sentiment collection interval in minutes",
    )
    
    enable_cross_platform: bool = Field(
        default=False,
        description="Enable cross-platform market data",
    )
    kalshi_api_key: Optional[SecretStr] = Field(
        default=None,
        description="Kalshi API key (auto-redacted in logs)",
    )
    cross_platform_update_interval_minutes: int = Field(
        default=5,
        description="Cross-platform update interval in minutes",
    )
    arbitrage_alert_threshold: float = Field(
        default=0.05,
        description="Minimum arbitrage opportunity size (5%)",
    )
    
    # Sentiment Engine Configuration
    sentiment_model: str = Field(
        default="distilbert-base-uncased-finetuned-sst-2-english",
        description="HuggingFace sentiment model name",
    )
    sentiment_min_confidence: float = Field(
        default=0.5,
        description="Minimum sentiment confidence threshold",
    )
    broker_api_url: str = Field(
        default="",
        description="Broker API base URL",
    )
    polymarket_username: str = Field(
        default="",
        description="Polymarket username (for Data API)",
    )

    # Data Provider Configuration
    data_provider_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="Data provider API key (auto-redacted in logs)",
    )
    data_provider_api_url: str = Field(
        default="",
        description="Data provider API base URL",
    )

    # Application Settings
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Logging level",
    )
    environment: Literal["development", "staging", "production"] = Field(
        default="development",
        description="Application environment",
    )

    # Risk Management Settings
    max_position_size_pct: Decimal = Field(
        default=Decimal("0.25"),
        description="Maximum position size as fraction of account equity (0.25 = 25%)",
    )
    max_position_size: Optional[Decimal] = Field(
        default=None,
        description="Optional absolute maximum position size in base currency (e.g., for regulatory caps)",
    )
    max_leverage: Decimal = Field(
        default=Decimal("1.0"),
        description="Maximum leverage (1.0 = no leverage)",
    )
    risk_per_trade: Decimal = Field(
        default=Decimal("0.02"),
        description="Risk per trade as decimal (0.02 = 2%)",
    )
    max_drawdown: Decimal = Field(
        default=Decimal("0.20"),
        description="Maximum drawdown threshold (0.20 = 20%)",
    )

    # Kelly Bet Sizing Settings
    kelly_base_fraction: float = Field(
        default=0.50,
        description="Base fractional Kelly (0.50 for paper trading - raised from 0.35 to increase position sizes)",
    )
    kelly_max_bet_fraction: float = Field(
        default=0.15,
        description="Maximum fraction of bankroll per bet (15% for paper trading - raised from 7%)",
    )
    kelly_max_total_exposure: float = Field(
        default=0.50,  # Raised to 50% for paper trading to test portfolio effects
        description="Maximum total exposure across all active bets (50% for paper trading)",
    )
    kelly_min_edge_threshold: float = Field(
        default=0.005,
        description="Minimum edge required to place a bet (0.5%, lowered from 1% for Polymarket spreads)",
    )
    kelly_rebalance_interval_seconds: int = Field(
        default=300,
        description="Time-based rebalancing interval in seconds (5 minutes)",
    )
    kelly_bankroll_change_threshold: float = Field(
        default=0.05,
        description="Bankroll change threshold to trigger rebalance (5%)",
    )
    kelly_correlation_decay_rate: float = Field(
        default=0.95,
        description="Correlation decay rate per hour",
    )
    kelly_calibration_alpha: float = Field(
        default=0.7,
        description="Weight for strategy probability in calibration",
    )
    kelly_uncertainty_shrinkage_factor: float = Field(
        default=0.0,  # DISABLED for paper trading - aligns with KellyConfig default
        description="Factor to adjust uncertainty-based shrinkage (0.0 = disabled for paper trading)",
    )
    kelly_drawdown_adjustment_enabled: bool = Field(
        default=False,  # DISABLED for paper trading - aligns with KellyConfig default
        description="Whether to adjust bet sizes based on current drawdown (disabled for paper trading)",
    )
    kelly_max_drawdown_threshold: float = Field(
        default=0.20,
        description="Maximum drawdown threshold for Kelly adjustments (20%)",
    )
    kelly_transaction_cost_rate: float = Field(
        default=0.005,  # 0.5% - matches Polymarket actual taker fees (0-0.5%)
        description="Transaction cost rate for Kelly calculations (0.5% for Polymarket taker fee)",
    )
    kelly_min_bet_size: Decimal = Field(
        default=Decimal("1.0"),
        description="Minimum bet size for Kelly calculations",
    )
    kelly_round_lot_size: Decimal = Field(
        default=Decimal("0.01"),
        description="Round lot size for Kelly position sizing",
    )

    # Drawdown Protection Settings
    drawdown_protection_enabled: bool = Field(
        default=False,  # DISABLED for paper trading
        description="Enable drawdown protection (disabled for paper trading to maximize signal capture)",
    )
    drawdown_cooldown_hours: int = Field(
        default=4,  # Reduced from 24 hours for paper trading
        description="Cooldown hours after drawdown breach (4h for paper trading, 24h for live)",
    )

    # Trading Settings
    default_timeframe: str = Field(
        default="1h",
        description="Default timeframe for data and signals",
    )
    enable_live_trading: bool = Field(
        default=False,
        description="Enable live trading (must be explicitly enabled)",
    )
    paper_trading: bool = Field(
        default=True,
        description="Use paper trading mode (simulated execution)",
    )
    fallback_to_paper_on_error: bool = Field(
        default=False,
        description="Fall back to paper trading if CLOB API fails (dangerous in production - should be False). Set via POLYTRADER_ALLOW_PAPER_FALLBACK.",
        validation_alias=AliasChoices("polytrader_allow_paper_fallback", "fallback_to_paper_on_error"),
    )

    # Cache Configuration
    cache_enabled: bool = Field(
        default=True,
        description="Enable caching",
    )
    cache_type: Literal["memory", "redis"] = Field(
        default="memory",
        description="Cache type: 'memory' for in-memory, 'redis' for Redis",
    )
    cache_maxsize: int = Field(
        default=1000,
        description="Maximum cache size (for in-memory cache)",
    )
    cache_default_ttl: int = Field(
        default=60,
        description="Default cache TTL in seconds",
    )
    # Redis Configuration (only used if cache_type="redis")
    # Accepts both REDIS_HOST and REDISHOST (Railway naming)
    redis_host: str = Field(
        default="",
        description="Redis host (required if cache_type=redis)",
        validation_alias=AliasChoices("redis_host", "redishost"),
    )
    redis_port: int = Field(
        default=6379,
        description="Redis port",
        validation_alias=AliasChoices("redis_port", "redisport"),
    )
    redis_db: int = Field(
        default=0,
        description="Redis database number",
    )
    redis_password: SecretStr = Field(
        default=SecretStr(""),
        description="Redis password (auto-redacted in logs)",
        validation_alias=AliasChoices("redis_password", "redispassword"),
    )
    # Legacy cache settings (for backward compatibility)
    data_cache_enabled: bool = Field(
        default=True,
        description="Enable data caching (deprecated, use cache_enabled)",
    )
    cache_ttl_seconds: int = Field(
        default=300,
        description="Cache TTL in seconds (deprecated, use cache_default_ttl)",
    )

    # API Settings
    api_host: str = Field(
        default="127.0.0.1",
        description="API server host",
    )
    api_port: int = Field(
        default=8000,
        description="API server port",
    )
    api_reload: bool = Field(
        default=True,
        description="Enable auto-reload in development",
    )

    # Safety API Authentication
    safety_api_key: Optional[SecretStr] = Field(
        default=None,
        description="API key for safety control endpoints (auto-redacted in logs). "
        "Set via SAFETY_API_KEY environment variable.",
    )

    # Orchestration Settings
    trading_loop_interval_seconds: int = Field(
        default=10,
        description="Main trading loop interval in seconds",
    )
    market_discovery_interval_minutes: int = Field(
        default=5,
        description="Market discovery task interval in minutes",
    )
    market_discovery_timeout_seconds: int = Field(
        default=3600,  # Phase 1: Increased to 3600s (1 hour) to accommodate aggressive retry strategies
        description="Timeout in seconds for market discovery task (Phase 1: allows for 60-300s rate limit backoff and The Graph fallback)",
    )
    signal_generation_timeout_seconds: int = Field(
        default=120,  # 2 minutes (was hard-coded to 45s)
        description="Timeout in seconds for signal generation task",
    )
    market_discovery_max_markets_per_run: int = Field(
        default=400,
        description="Cap on markets to discover per scheduled run (avoids timeout; 0 = no cap)",
    )
    market_discovery_batch_size: int = Field(
        default=50,
        description="Markets per API batch in discovery (smaller = shorter DB session hold, fewer connection resets)",
    )
    market_discovery_slow_threshold_seconds: int = Field(
        default=600,
        description="Log warning when discovery run exceeds this duration (seconds); 600 allows ~10min runs; tune with batch size / max_markets_per_run to stay under task timeout",
    )
    signal_generation_interval_minutes: int = Field(
        default=1,
        description="Signal generation task interval in minutes",
    )
    max_factor_age_minutes: float = Field(
        default=90.0,
        description="Maximum age of factor scores (minutes) before staleness circuit breaker nullifies them. Aligned to Tier 2 calculation interval (60 min) + 30 min buffer for execution time.",
    )
    max_trades_per_cycle: int = Field(
        default=10,
        description="Maximum number of orders to create per signal cycle. Markets processed = 2x this value.",
    )
    max_markets_per_signal_cycle: int = Field(
        default=0,
        description="Cap on markets per signal planning cycle (0 = no cap). Reduces worst-case latency when many markets are open.",
    )
    signal_aggregation_min_confidence: float = Field(
        default=0.1,
        description="Minimum confidence for aggregated signals (0.1 for paper trading - lowered from 0.3 to allow statistical arbitrage signals through)",
    )
    signal_aggregation_method: str = Field(
        default="max_confidence",
        description="Signal aggregation method: weighted_average, max_confidence, majority_vote, consensus. max_confidence picks the single highest-confidence strategy per (market, outcome) pair.",
    )
    signal_dedup_bucket_minutes: int = Field(
        default=5,
        description="Time bucket size for signal deduplication in minutes. Signals are deduplicated within each bucket.",
    )
    signal_dedup_strength_threshold: float = Field(
        default=0.05,
        description="Minimum strength change (0.0-1.0) to trigger signal update. 0.05 means 5% change required.",
    )
    resolution_monitoring_interval_minutes: int = Field(
        default=10,
        description="Resolution monitoring task interval in minutes",
    )
    health_check_interval_seconds: int = Field(
        default=60,
        description="Health check interval in seconds",
    )
    pipeline_stale_threshold_seconds: float = Field(
        default=60.0,
        description="Seconds without message before a subscription is stale (PipelineMonitor). Set via PIPELINE_STALE_THRESHOLD_SECONDS. Set higher on Railway if Polymarket streams are slow (e.g. 120–180).",
    )

    # Data Retention Configuration
    # Application-level retention policies for high-growth tables (orderbook, OHLCV, trades)
    # See: src/polytrader/data/storage/retention_manager.py
    # See: docs/audit/F6_RETENTION_POLICY_REPORT.md
    orderbook_retention_days: int = Field(
        default=30,
        ge=7,
        le=365,
        description="Orderbook snapshots retention period in days (30 recommended for cost optimization)",
    )
    ohlcv_retention_days: int = Field(
        default=365,
        ge=30,
        le=1825,
        description="OHLCV bars retention period in days (1 year default, 5 years max)",
    )
    trades_retention_days: int = Field(
        default=730,
        ge=365,
        le=2555,
        description="Trades retention period in days (2 years default, 7 years max for compliance)",
    )
    market_context_retention_days: int = Field(
        default=90,
        ge=7,
        le=365,
        description="Market context retention period in days (90 days default)",
    )
    flow_metrics_retention_days: int = Field(
        default=14,
        ge=3,
        le=90,
        description="Market flow metrics retention period in days (14 days default, largest table by growth rate)",
    )
    strategy_results_retention_days: int = Field(
        default=30,
        ge=7,
        le=365,
        description="Strategy results retention period in days (30 days default)",
    )

    # Intelligence Service Configuration
    intelligence_enabled: bool = Field(
        default=True,
        description="Enable intelligence service",
    )
    intelligence_discovery_interval_minutes: int = Field(
        default=15,
        description="Market discovery interval for intelligence (minutes)",
    )
    intelligence_collection_interval_minutes: int = Field(
        default=5,
        description="Data collection interval for intelligence (minutes)",
    )
    intelligence_analysis_interval_minutes: int = Field(
        default=60,
        description="Analysis interval for intelligence (minutes)",
    )
    intelligence_discovery_timeout_seconds: int = Field(
        default=300,
        description="Timeout for intelligence market discovery (seconds); aligns with paper-trading discovery timeout",
    )
    high_value_market_threshold: float = Field(
        default=100000.0,
        description="Liquidity threshold for high-value markets ($)",
    )
    medium_value_market_threshold: float = Field(
        default=10000.0,
        description="Liquidity threshold for medium-value markets ($)",
    )
    high_value_collection_interval_seconds: int = Field(
        default=300,
        description="Collection interval for high-value markets (seconds)",
    )
    medium_value_collection_interval_seconds: int = Field(
        default=900,
        description="Collection interval for medium-value markets (seconds)",
    )
    low_value_collection_interval_seconds: int = Field(
        default=3600,
        description="Collection interval for low-value markets (seconds)",
    )
    min_market_quality_score: float = Field(
        default=0.3,
        description="Minimum market quality score for analysis",
    )
    min_liquidity_for_analysis: float = Field(
        default=1000.0,
        description="Minimum liquidity for market analysis ($)",
    )
    intelligence_cache_ttl_seconds: int = Field(
        default=3900,  # 65 min - must outlast analysis interval (60 min)
        description="TTL for intelligence cache entries (seconds)",
    )
    max_cached_markets: int = Field(
        default=5000,
        description="Maximum number of markets to cache intelligence for",
    )
    
    # Whale Tracking Configuration
    whale_tracking_enabled: bool = Field(
        default=True,
        description="Enable whale tracking and monitoring",
    )
    whale_monitoring_interval_minutes: int = Field(
        default=15,
        description="Whale position monitoring interval (minutes)",
    )
    whale_alert_threshold_usd: float = Field(
        default=10000.0,
        description="Minimum position change to generate whale alert ($)",
    )

    # Tiered Whale Monitoring Configuration
    whale_tier1_interval_minutes: int = Field(
        default=2,
        ge=1,
        le=15,
        description="Hot whale monitoring interval (2 min) - active in last 24h OR has open positions",
    )
    whale_tier2_interval_minutes: int = Field(
        default=5,
        ge=2,
        le=30,
        description="Warm whale monitoring interval (5 min) - active in last 7 days",
    )
    whale_tier3_interval_minutes: int = Field(
        default=15,
        ge=5,
        le=60,
        description="Cold whale monitoring interval (15 min) - all other curated whales",
    )
    whale_tier1_max_count: int = Field(
        default=20,
        ge=5,
        le=50,
        description="Maximum whales in Tier 1 (hot) - prevents API overload",
    )
    whale_activity_hot_window_hours: int = Field(
        default=24,
        ge=1,
        le=72,
        description="Hours of inactivity before demotion from Tier 1 to Tier 2",
    )
    whale_activity_warm_window_days: int = Field(
        default=7,
        ge=1,
        le=30,
        description="Days of inactivity before demotion from Tier 2 to Tier 3",
    )
    whale_min_position_size_usd: float = Field(
        default=5000.0,
        description="Minimum position size for whale detection ($) - lowered from $10K",
    )
    whale_min_position_size_known_usd: float = Field(
        default=3000.0,
        description="Minimum position size for known profitable whales ($)",
    )

    # Insider Detection Configuration
    insider_detection_enabled: bool = Field(
        default=True,
        description="Enable insider trading detection",
    )
    insider_detection_interval_hours: int = Field(
        default=24,
        description="Insider detection analysis interval (hours)",
    )
    insider_score_threshold: float = Field(
        default=0.7,
        description="Insider score threshold for flagging (0-1)",
    )
    
    # UMA Resolution Intelligence Configuration
    uma_risk_detection_enabled: bool = Field(
        default=False,
        description="Enable UMA resolution risk detection",
    )
    uma_enabled: bool = Field(
        default=False,
        description="Enable UMA monitoring service",
    )
    uma_polygon_rpc_url: str = Field(
        default="https://polygon-rpc.com",
        description="Polygon RPC URL for UMA contracts",
    )
    uma_ethereum_rpc_url: str = Field(
        default="https://eth.llamarpc.com",
        description="Ethereum RPC URL for UMA token",
    )
    uma_update_interval_seconds: int = Field(
        default=60,
        description="UMA data update interval in seconds",
    )
    uma_cache_ttl_seconds: int = Field(
        default=300,
        description="UMA data cache TTL in seconds",
    )
    
    # Unified Signals Configuration (HYBRID - Feature Flagged)
    use_unified_signals: bool = Field(
        default=True,  # ENABLED: 2026-01-21 - Testing in paper trading
        description="Enable unified signal fusion engine (default: OFF for safety)",
    )
    unified_signals_training_mode: bool = Field(
        default=True,
        description="Training mode: reduce position sizes by 50% for first 30 days",
    )
    unified_signals_timeout_ms: int = Field(
        default=750,
        ge=100,
        le=5000,
        description="Timeout for unified signal generation in milliseconds",
    )
    unified_signals_min_sources: int = Field(
        default=2,
        ge=1,
        le=10,
        description="Minimum number of signal sources required to generate unified signal",
    )
    unified_signals_staleness_threshold_seconds: int = Field(
        default=300,
        ge=60,
        le=3600,
        description="Signal staleness threshold in seconds (5 minutes default)",
    )

    # Agent 08: Entry timing optimizer (ENTER/WAIT/SKIP) for paper and live trading
    use_entry_timing_optimizer: bool = Field(
        default=True,
        description="Use EntryTimingOptimizer for timing decisions (Agent 08 time decay)",
    )
    # Agent 08: Optional threshold overrides (None = use EntryTimingOptimizer defaults)
    agent_08_weak_signal_threshold: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Agent 08: weak signal cutoff (below this + near expiry -> SKIP)",
    )
    agent_08_near_expiry_hours: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=24.0,
        description="Agent 08: hours to close below which near-expiry rules apply",
    )
    agent_08_strong_signal_early_enter: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Agent 08: signal >= this -> ENTER even before optimal window",
    )
    agent_08_in_window_min_signal: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Agent 08: min signal score to ENTER when in optimal window (default 0.3)",
    )
    paper_disable_entry_timing_optimizer: bool = Field(
        default=False,
        description="If True and paper_trading, do not use EntryTimingOptimizer (no WAIT/SKIP). Paper-only.",
    )

    # ExecutionValidator overrides (optional; None = use TradePlanner defaults; paper can set looser values)
    execution_validator_max_spread_pct: Optional[float] = Field(
        default=None,
        ge=1.0,
        le=50.0,
        description="Max spread pct to accept (default 10). Override for paper e.g. 20. Set via EXECUTION_VALIDATOR_MAX_SPREAD_PCT.",
    )
    execution_validator_min_execution_price: Optional[float] = Field(
        default=None,
        ge=0.01,
        le=0.5,
        description="Min execution price (default 0.03). Set via EXECUTION_VALIDATOR_MIN_EXECUTION_PRICE.",
    )
    execution_validator_max_execution_price: Optional[float] = Field(
        default=None,
        ge=0.5,
        le=1.0,
        description="Max execution price (default 0.97). Paper may use 0.98-0.99. Set via EXECUTION_VALIDATOR_MAX_EXECUTION_PRICE.",
    )
    execution_validator_min_net_edge_pct: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description="Min net edge after costs pct (default 1.5). Set via EXECUTION_VALIDATOR_MIN_NET_EDGE_PCT.",
    )

    circuit_breaker_failure_threshold: int = Field(
        default=5,
        description="Number of failures before circuit breaker opens",
    )
    circuit_breaker_timeout_seconds: int = Field(
        default=60,
        description="Circuit breaker timeout in seconds",
    )
    max_concurrent_tasks: int = Field(
        default=10,
        description="Maximum concurrent async tasks",
    )

    # Orderbook Streaming Configuration
    orderbook_streaming_enabled: bool = Field(
        default=False,
        description="Enable real-time orderbook streaming via WebSocket. "
        "Disable when data-collection runs as a separate service (default) to avoid "
        "duplicate writes to orderbook_snapshots with uncorrected per-token prices. "
        "The data-collection service writes Gamma-corrected snapshots; this writer does not.",
    )

    # Real-time Arbitrage Detection Configuration
    realtime_arbitrage_enabled: bool = Field(
        default=True,
        description="Enable real-time statistical arbitrage detection via WebSocket. Set to false when data collection is a separate service to avoid duplicate WebSocket and 100% stale subscription_health_check. Set via POLYTRADER_REALTIME_ARBITRAGE_ENABLED.",
        validation_alias=AliasChoices("polytrader_realtime_arbitrage_enabled", "realtime_arbitrage_enabled"),
    )
    realtime_arbitrage_min_deviation: Decimal = Field(
        default=Decimal("0.003"),
        ge=Decimal("0.001"),
        le=Decimal("0.10"),
        description="Minimum price sum deviation (0.3% default) to trigger arbitrage signal",
    )
    realtime_arbitrage_cooldown_seconds: float = Field(
        default=5.0,
        ge=1.0,
        le=60.0,
        description="Cooldown seconds between arbitrage signals for same market",
    )
    orderbook_max_snapshot_history: int = Field(
        default=1000,
        ge=10,
        description="Maximum number of orderbook snapshots to keep in memory per market",
    )
    orderbook_update_latency_ms: int = Field(
        default=100,
        ge=10,
        le=1000,
        description="Target orderbook update latency in milliseconds",
    )
    orderbook_large_order_threshold_usd: Decimal = Field(
        default=Decimal("1000"),
        ge=Decimal("100"),
        description="Dollar threshold for detecting large orders (whale watching)",
    )
    orderbook_min_imbalance_ratio: float = Field(
        default=2.0,
        ge=1.0,
        description="Minimum bid/ask imbalance ratio for orderflow signals",
    )
    orderbook_min_informed_score: float = Field(
        default=0.6,
        ge=0.0,
        le=1.0,
        description="Minimum informed trading score for orderflow signals",
    )

    # New Trader Detection Configuration (Real-time via Polygon RPC)
    trader_detection_enabled: bool = Field(
        default=False,
        description="Enable real-time new trader detection via Polygon WebSocket",
    )
    trader_detection_mode: str = Field(
        default="websocket",
        description="Detection mode: 'polling' (subgraph, ~5min delay) or 'websocket' (Polygon RPC, <500ms)",
    )
    polygon_wss_url: str = Field(
        default="",
        description="Polygon WebSocket RPC URL (e.g., wss://polygon-mainnet.g.alchemy.com/v2/YOUR_KEY)",
    )
    polygon_http_url: str = Field(
        default="https://polygon-rpc.com",
        description="Polygon HTTP RPC URL for fallback queries",
    )
    trader_detection_poll_interval_seconds: int = Field(
        default=60,
        ge=10,
        le=300,
        description="Poll interval for MVP mode (seconds)",
    )
    trader_detection_min_trade_usd: Decimal = Field(
        default=Decimal("500"),
        ge=Decimal("100"),
        description="Minimum trade size (USD) to detect - calibrated to top ~0.5% of trades",
    )
    trader_detection_high_value_usd: Decimal = Field(
        default=Decimal("1000"),
        ge=Decimal("500"),
        description="High-value threshold for immediate profiling/alerting (USD)",
    )
    trader_detection_lookback_minutes: int = Field(
        default=90,
        ge=5,
        le=180,
        description="How far back to look on each poll (minutes). Must exceed Goldsky subgraph indexing delay (40-65+ min observed).",
    )
    trader_detection_min_win_rate: float = Field(
        default=0.55,
        ge=0.0,
        le=1.0,
        description="Minimum win rate to add trader to whale tracking",
    )
    # CTF Exchange contract addresses (Polymarket)
    ctf_exchange_current: str = Field(
        default="0xC5d563A36AE78145C45a50134d48A1215220f80a",
        description="Current CTF Exchange contract (NegRisk multi-outcome)",
    )
    ctf_exchange_legacy: str = Field(
        default="0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E",
        description="Legacy CTF Exchange contract (binary markets)",
    )

    # The Graph Subgraph Configuration (Polymarket on-chain data)
    subgraph_enabled: bool = Field(
        default=True,
        description="Enable The Graph subgraph queries for on-chain data",
    )
    subgraph_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="The Graph API key (auto-redacted in logs)",
    )
    subgraph_base_url: str = Field(
        default="https://gateway.thegraph.com/api",
        description="The Graph gateway base URL",
    )
    # Polymarket subgraph IDs on The Graph Network
    subgraph_activity_id: str = Field(
        default="Bx1W4S7kDVxs9gC3s2G6DS8kdNBJNVhMviCtin2DiBp",
        description="Polymarket Activity subgraph ID (trades, redemptions)",
    )
    subgraph_pnl_id: str = Field(
        default="6c58N5U4MtQE2Y8njfVrrAfRykzfqajMGeTMEvMmskVz",
        description="Polymarket PnL subgraph ID (positions, realized P&L)",
    )
    subgraph_oi_id: str = Field(
        default="ELaW6RtkbmYNmMMU6hEPsghG9Ko3EXSmiRkH855M4qfF",
        description="Polymarket Open Interest subgraph ID",
    )
    subgraph_main_id: str = Field(
        default="81Dm16JjuFSrqz813HysXoUPvzTwE7fsfPk2RTf66nyC",
        description="Main Polymarket subgraph ID",
    )
    subgraph_request_timeout_seconds: int = Field(
        default=30,
        ge=5,
        le=120,
        description="Timeout for subgraph queries in seconds",
    )
    subgraph_max_retries: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum retries for failed subgraph queries",
    )
    subgraph_cache_ttl_seconds: int = Field(
        default=60,
        ge=10,
        le=3600,
        description="Cache TTL for subgraph query results in seconds",
    )
    
    # Alchemy RPC Configuration (for real-time blockchain events)
    alchemy_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="Alchemy API key for Polygon RPC and WebSocket (auto-redacted in logs)",
    )
    alchemy_polygon_https_url: str = Field(
        default="",
        description="Alchemy Polygon HTTPS RPC URL (auto-constructed if alchemy_api_key provided)",
    )
    alchemy_polygon_wss_url: str = Field(
        default="",
        description="Alchemy Polygon WebSocket URL (auto-constructed if alchemy_api_key provided)",
    )

    # Risk Management & Automation Configuration
    risk_monitoring_enabled: bool = Field(
        default=True,
        description="Enable automated risk monitoring (stop-loss, take-profit)",
    )
    risk_monitoring_interval_seconds: int = Field(
        default=60,
        ge=10,
        le=300,
        description="Position monitoring interval in seconds",
    )
    stop_loss_default_pct: float = Field(
        default=0.10,
        ge=0.01,
        le=0.50,
        description="Default stop-loss percentage (10% = 0.10)",
    )
    take_profit_default_pct: float = Field(
        default=0.20,
        ge=0.01,
        le=2.0,
        description="Default take-profit percentage (20% = 0.20)",
    )
    trailing_stop_default_pct: float = Field(
        default=0.05,
        ge=0.01,
        le=0.30,
        description="Default trailing stop distance percentage (5% = 0.05)",
    )
    max_slippage_on_exit: float = Field(
        default=0.02,
        ge=0.0,
        le=0.10,
        description="Maximum acceptable slippage on exit orders (2% = 0.02)",
    )
    enable_portfolio_stops: bool = Field(
        default=True,
        description="Enable portfolio-level stop-loss",
    )
    portfolio_max_drawdown_pct: float = Field(
        default=0.15,
        ge=0.05,
        le=0.50,
        description="Maximum portfolio drawdown before stopping (15% = 0.15)",
    )
    auto_create_stop_loss: bool = Field(
        default=False,
        description="Automatically create stop-loss on every position entry",
    )
    auto_create_take_profit: bool = Field(
        default=False,
        description="Automatically create take-profit on every position entry",
    )

    # Tail Position Monitoring (Taleb-Style Optionality Exits)
    tail_position_monitoring_enabled: bool = Field(
        default=True,
        description="Enable Taleb-style tail position monitoring (optionality-based exits)",
    )
    tail_max_daily_bleed_pct: float = Field(
        default=0.002,
        ge=0.0001,
        le=0.01,
        description="Maximum daily bleed from tail positions (0.2% = 0.002)",
    )
    tail_min_optionality_ratio: float = Field(
        default=5.0,
        ge=1.0,
        le=20.0,
        description="Minimum optionality/theta ratio to keep position (exit when < 5)",
    )
    tail_auto_execute_exits: bool = Field(
        default=False,
        description="Automatically execute exits when optionality exhausted (requires review)",
    )

    # Dynamic Recalibration Pipeline (Bill Benter Concept)
    recalibration_enabled: bool = Field(
        default=True,
        description="Enable dynamic factor/strategy recalibration based on IC performance",
    )
    recalibration_ic_check_hours: float = Field(
        default=1.0,
        ge=0.5,
        le=24.0,
        description="Interval for IC drift check in hours",
    )
    recalibration_weight_update_hours: float = Field(
        default=24.0,
        ge=6.0,
        le=168.0,
        description="Interval for weight optimization in hours",
    )
    recalibration_retirement_check_hours: float = Field(
        default=168.0,
        ge=24.0,
        le=720.0,
        description="Interval for factor retirement check in hours (default: weekly)",
    )
    recalibration_ic_drift_threshold: float = Field(
        default=0.15,
        ge=0.05,
        le=0.50,
        description="IC drift threshold to trigger weight update (15% = 0.15)",
    )
    recalibration_dry_run: bool = Field(
        default=False,
        description="If True, log recalibration changes without applying them",
    )

    # Alternative Data Quality Control Settings
    alt_data_min_news_credibility: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Minimum news source credibility score (Tier 3+)",
    )
    alt_data_min_social_credibility: float = Field(
        default=0.3,
        ge=0.0,
        le=1.0,
        description="Minimum social media author credibility score",
    )
    alt_data_min_engagement: float = Field(
        default=10.0,
        ge=1.0,
        description="Minimum engagement score for social posts (upvotes+comments)",
    )
    alt_data_require_cross_validation: bool = Field(
        default=True,
        description="Require 2+ independent sources for high-confidence signals",
    )
    alt_data_min_sources: int = Field(
        default=2,
        ge=1,
        le=5,
        description="Minimum number of sources required for cross-validation",
    )
    alt_data_min_signal_confidence: float = Field(
        default=0.6,
        ge=0.0,
        le=1.0,
        description="Minimum confidence threshold for alternative data signals",
    )
    alt_data_min_quality_score: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Minimum overall quality score for signals",
    )

    # Alert Delivery Configuration (Phase 4.1)
    slack_alerts_enabled: bool = Field(
        default=False,
        description="Enable Slack alert notifications",
    )
    slack_webhook_url: SecretStr = Field(
        default=SecretStr(""),
        description="Slack webhook URL for alert delivery (auto-redacted in logs)",
    )
    email_alerts_enabled: bool = Field(
        default=False,
        description="Enable email alert notifications",
    )
    sendgrid_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="SendGrid API key for email delivery (auto-redacted in logs)",
    )
    alert_email_recipients: str = Field(
        default="",
        description="Comma-separated list of email recipients for alerts",
    )
    pagerduty_enabled: bool = Field(
        default=False,
        description="Enable PagerDuty for critical alerts",
    )
    pagerduty_integration_key: SecretStr = Field(
        default=SecretStr(""),
        description="PagerDuty integration key (auto-redacted in logs)",
    )

    @field_validator("risk_per_trade", "max_drawdown")
    @classmethod
    def validate_risk_percentage(cls, v: Decimal) -> Decimal:
        """Validate risk percentages are in valid range [0, 1].

        Args:
            v: Risk percentage as decimal.

        Returns:
            Validated decimal.

        Raises:
            ConfigurationError: If value is outside [0, 1] range.
        """
        if v < Decimal("0") or v > Decimal("1"):
            raise ConfigurationError(
                f"Risk percentage must be between 0 and 1, got {v}",
                context={"field": "risk_per_trade", "value": str(v)},
            )
        return v

    @field_validator("max_leverage")
    @classmethod
    def validate_leverage(cls, v: Decimal) -> Decimal:
        """Validate leverage is >= 1.0.

        Args:
            v: Leverage value.

        Returns:
            Validated decimal.

        Raises:
            ConfigurationError: If leverage < 1.0.
        """
        if v < Decimal("1.0"):
            raise ConfigurationError(
                f"Leverage must be >= 1.0, got {v}",
                context={"field": "max_leverage", "value": str(v)},
            )
        return v

    @field_validator("max_position_size_pct")
    @classmethod
    def validate_position_size_pct(cls, v: Decimal) -> Decimal:
        """Validate position size percentage is in valid range.

        Args:
            v: Position size percentage.

        Returns:
            Validated decimal.

        Raises:
            ConfigurationError: If percentage not in (0, 1].
        """
        if v <= Decimal("0") or v > Decimal("1"):
            raise ConfigurationError(
                f"Max position size percentage must be in (0, 1], got {v}",
                context={"field": "max_position_size_pct", "value": str(v)},
            )
        return v

    @field_validator("max_position_size")
    @classmethod
    def validate_position_size(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        """Validate position size is positive if provided.

        Args:
            v: Position size (optional).

        Returns:
            Validated decimal or None.

        Raises:
            ConfigurationError: If position size <= 0.
        """
        if v is not None and v <= Decimal("0"):
            raise ConfigurationError(
                f"Max position size must be > 0 or None, got {v}",
                context={"field": "max_position_size", "value": str(v)},
            )
        return v

    @field_validator("broker_api_key", "broker_api_secret")
    @classmethod
    def validate_broker_credentials(cls, v: SecretStr, info) -> SecretStr:
        """Validate broker credentials are provided when live trading is enabled.

        Note: This validation only runs if enable_live_trading is True.
        We can't check other fields in field_validator, so we do this in model_validator.
        """
        return v

    @field_validator("cache_type")
    @classmethod
    def validate_cache_type(cls, v: str) -> str:
        """Validate cache type is valid.

        Args:
            v: Cache type.

        Returns:
            Validated cache type.

        Raises:
            ConfigurationError: If cache type is invalid.
        """
        if v not in ("memory", "redis"):
            raise ConfigurationError(
                f"cache_type must be 'memory' or 'redis', got {v}",
                context={"field": "cache_type", "value": v},
            )
        return v

    @field_validator("cache_maxsize", "cache_default_ttl")
    @classmethod
    def validate_cache_settings(cls, v: int, info) -> int:
        """Validate cache settings are positive.

        Args:
            v: Cache setting value.
            info: Field info.

        Returns:
            Validated value.

        Raises:
            ConfigurationError: If value <= 0.
        """
        if v <= 0:
            field_name = info.field_name if hasattr(info, "field_name") else "cache_setting"
            raise ConfigurationError(
                f"{field_name} must be > 0, got {v}",
                context={"field": field_name, "value": v},
            )
        return v

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        """Validate settings after initialization."""
        # Validate database URL is provided (required)
        if not self.database_url:
            raise ConfigurationError(
                "DATABASE_URL environment variable is required. "
                "See .env.example for configuration template.",
            )
        
        # Validate broker credentials if live trading is enabled
        if self.enable_live_trading and not self.paper_trading:
            if not self.broker_api_key.get_secret_value():
                raise ConfigurationError(
                    "broker_api_key is required when enable_live_trading=True and paper_trading=False",
                )
            if not self.broker_api_secret.get_secret_value():
                raise ConfigurationError(
                    "broker_api_secret is required when enable_live_trading=True and paper_trading=False",
                )
            # Note: passphrase may be optional depending on broker
            if not self.broker_api_url:
                raise ConfigurationError(
                    "broker_api_url is required when enable_live_trading=True and paper_trading=False",
                )
        
        # Validate Redis configuration if cache_type is redis
        if self.cache_type == "redis" and not self.redis_host:
            raise ConfigurationError(
                "redis_host is required when cache_type='redis'",
            )
        
        # Validate cache TTL is reasonable (not too short, not too long)
        if self.cache_default_ttl < 1:
            raise ConfigurationError(
                f"cache_default_ttl must be >= 1 second, got {self.cache_default_ttl}",
            )
        if self.cache_default_ttl > 86400:  # 24 hours
            logger = _get_logger()
            logger.warning(
                "cache_ttl_very_long",
                ttl=self.cache_default_ttl,
                message="Cache TTL is very long (>24 hours), consider shorter TTL for better data freshness",
            )

        return self

    def is_development(self) -> bool:
        """Check if running in development environment.

        Returns:
            True if environment is development.
        """
        return self.environment == "development"

    def is_production(self) -> bool:
        """Check if running in production environment.

        Returns:
            True if environment is production.
        """
        return self.environment == "production"

    def is_live_trading_enabled(self) -> bool:
        """Check if live trading is enabled.

        Returns:
            True if live trading is enabled and not in paper trading mode.
        """
        return self.enable_live_trading and not self.paper_trading

    def get_database_url_safe(self) -> str:
        """Get database URL with credentials masked for logging.

        Returns:
            Database URL with password masked.
        """
        # Simple masking: replace password in connection string
        if "@" in self.database_url and ":" in self.database_url.split("@")[0]:
            parts = self.database_url.split("@")
            if len(parts) == 2:
                user_pass = parts[0].split("://")[-1]
                if ":" in user_pass:
                    user = user_pass.split(":")[0]
                    masked = f"{self.database_url.split('://')[0]}://{user}:***@{parts[1]}"
                    return masked
        return self.database_url

    def get_kelly_config(self) -> "KellyConfig":
        """Create KellyConfig from Settings.

        Returns:
            KellyConfig instance with values from Settings.
        """
        from polytrader.risk.polymarket.kelly.config import KellyConfig

        return KellyConfig(
            base_fraction=self.kelly_base_fraction,
            max_bet_fraction=self.kelly_max_bet_fraction,
            max_total_exposure=self.kelly_max_total_exposure,
            min_edge_threshold=self.kelly_min_edge_threshold,
            rebalance_interval_seconds=self.kelly_rebalance_interval_seconds,
            bankroll_change_threshold=self.kelly_bankroll_change_threshold,
            correlation_decay_rate=self.kelly_correlation_decay_rate,
            calibration_alpha=self.kelly_calibration_alpha,
            uncertainty_shrinkage_factor=self.kelly_uncertainty_shrinkage_factor,
            drawdown_adjustment_enabled=self.kelly_drawdown_adjustment_enabled,
            max_drawdown_threshold=self.kelly_max_drawdown_threshold,
            transaction_cost_rate=self.kelly_transaction_cost_rate,
            min_bet_size=self.kelly_min_bet_size,
            round_lot_size=self.kelly_round_lot_size,
        )


# Global settings instance (lazy-loaded)
_settings: Settings | None = None


def _create_settings_without_env_file() -> Settings:
    """Create Settings instance without .env file (for sandboxed environments).
    
    Returns:
        Settings instance that only uses environment variables and defaults.
    """
    # Create a config without env_file - copy all settings except env_file
    original_config = Settings.model_config
    config_dict = {
        "env_file_encoding": original_config.get("env_file_encoding", "utf-8"),
        "env_ignore_empty": original_config.get("env_ignore_empty", True),
        "case_sensitive": original_config.get("case_sensitive", False),
        "extra": original_config.get("extra", "ignore"),
        # Explicitly set env_file to None to skip .env file loading
        "env_file": None,
    }
    
    # Create a new class that inherits from Settings but with modified config
    class SettingsWithoutEnvFile(Settings):
        model_config = SettingsConfigDict(**config_dict)
    
    # Return instance of the new class
    return SettingsWithoutEnvFile()


def get_settings() -> Settings:
    """Get or create the global settings instance.

    Settings are loaded once and cached. Subsequent calls return the same instance.
    If .env file cannot be accessed, falls back to environment variables only.

    Returns:
        Settings instance.

    Example:
        ```python
        from polytrader.core.config import get_settings

        settings = get_settings()
        if settings.is_development():
            print("Running in development mode")
        ```
    """
    global _settings
    if _settings is None:
        try:
            _settings = Settings()
        except (PermissionError, OSError) as e:
            # If .env file access fails, create settings without it
            if ".env" in str(e) or "Operation not permitted" in str(e) or "Permission denied" in str(e):
                _settings = _create_settings_without_env_file()
            else:
                raise
    return _settings


def reload_settings() -> Settings:
    """Reload settings from environment (useful for testing).

    If .env file cannot be accessed, falls back to environment variables only.

    Returns:
        New Settings instance.
    """
    global _settings
    try:
        _settings = Settings()
    except (PermissionError, OSError) as e:
        # If .env file access fails, create settings without it
        if ".env" in str(e) or "Operation not permitted" in str(e) or "Permission denied" in str(e):
            _settings = _create_settings_without_env_file()
        else:
            raise
    return _settings


class ConfigManager:
    """Enhanced configuration manager with hot-reloading support.

    Provides:
    - Hot-reloading of configuration
    - Automatic file watching (polling-based)
    - Environment-specific configs
    - Config change notifications
    - Validation on reload
    """

    # Default polling interval for file watching (seconds)
    DEFAULT_POLL_INTERVAL = 30

    def __init__(self):
        """Initialize config manager."""
        self._settings = Settings()
        self._listeners: list[callable] = []
        self._last_reload_time = None
        self._env_file_mtime: Optional[float] = None
        self._watching = False
        self._watch_task: Optional[asyncio.Task] = None

        # Track env file modification time
        self._update_env_file_mtime()
    
    def get_settings(self) -> Settings:
        """Get current settings.
        
        Returns:
            Current Settings instance.
        """
        return self._settings
    
    def reload(self, validate: bool = True) -> Settings:
        """Reload configuration with optional validation.
        
        Args:
            validate: Whether to validate config after reload.
        
        Returns:
            New Settings instance.
        
        Raises:
            ConfigurationError: If validation fails.
        """
        old_settings = self._settings
        new_settings = Settings()
        
        # Validate if requested
        if validate:
            # Basic validation - check critical settings
            if not new_settings.database_url:
                raise ConfigurationError("database_url is required")
        
        # Update settings
        self._settings = new_settings
        self._last_reload_time = datetime.now(timezone.utc)
        
        # Notify listeners
        self._notify_listeners(old_settings, new_settings)
        
        _get_logger().info("configuration_reloaded", validation=validate)
        
        return new_settings
    
    def register_listener(self, callback: callable) -> None:
        """Register a callback for config change notifications.
        
        Args:
            callback: Callback function that receives (old_settings, new_settings).
        """
        self._listeners.append(callback)
    
    def _notify_listeners(self, old_settings: Settings, new_settings: Settings) -> None:
        """Notify all listeners of config changes.
        
        Args:
            old_settings: Previous settings.
            new_settings: New settings.
        """
        for listener in self._listeners:
            try:
                listener(old_settings, new_settings)
            except Exception as e:
                _get_logger().error("config_listener_error", error=str(e), listener=str(listener))
    
    def get_environment_config(self, environment: str) -> Settings:
        """Get environment-specific configuration.
        
        Args:
            environment: Environment name (development, staging, production).
        
        Returns:
            Settings instance for environment.
        """
        # Load base settings
        settings = Settings()
        
        # Apply environment-specific overrides
        # In practice, would load from environment-specific config files
        if environment == "production":
            # Production defaults
            settings.log_level = "INFO"
            settings.paper_trading = False
        elif environment == "staging":
            # Staging defaults
            settings.log_level = "DEBUG"
            settings.paper_trading = True
        else:  # development
            # Development defaults
            settings.log_level = "DEBUG"
            settings.paper_trading = True

        return settings

    def _update_env_file_mtime(self) -> None:
        """Update the tracked modification time of the .env file."""
        try:
            env_path = Path(".env")
            if env_path.exists():
                self._env_file_mtime = env_path.stat().st_mtime
            else:
                self._env_file_mtime = None
        except OSError:
            self._env_file_mtime = None

    def _check_env_file_changed(self) -> bool:
        """Check if the .env file has been modified.

        Returns:
            True if the file has changed since last check.
        """
        try:
            env_path = Path(".env")
            if not env_path.exists():
                return False

            current_mtime = env_path.stat().st_mtime
            if self._env_file_mtime is None:
                self._env_file_mtime = current_mtime
                return False

            return current_mtime > self._env_file_mtime
        except OSError:
            return False

    async def start_watching(self, poll_interval: int = None) -> None:
        """Start watching for configuration file changes.

        Args:
            poll_interval: Polling interval in seconds (default: 30).
        """
        if self._watching:
            _get_logger().warning("config_watching_already_started")
            return

        interval = poll_interval or self.DEFAULT_POLL_INTERVAL
        self._watching = True
        self._watch_task = asyncio.create_task(self._watch_loop(interval))
        _get_logger().info("config_watching_started", poll_interval=interval)

    async def stop_watching(self) -> None:
        """Stop watching for configuration file changes."""
        self._watching = False
        if self._watch_task:
            self._watch_task.cancel()
            try:
                await self._watch_task
            except asyncio.CancelledError:
                pass
            self._watch_task = None
        _get_logger().info("config_watching_stopped")

    async def _watch_loop(self, poll_interval: int) -> None:
        """Background task that polls for configuration changes.

        Args:
            poll_interval: Polling interval in seconds.
        """
        while self._watching:
            try:
                await asyncio.sleep(poll_interval)

                if self._check_env_file_changed():
                    _get_logger().info("config_file_changed_detected")
                    try:
                        self.reload(validate=True)
                        self._update_env_file_mtime()
                    except Exception as e:
                        _get_logger().error(
                            "config_hot_reload_failed",
                            error=str(e),
                            exc_info=True,
                        )
            except asyncio.CancelledError:
                break
            except Exception as e:
                _get_logger().error("config_watch_loop_error", error=str(e))

    @property
    def is_watching(self) -> bool:
        """Check if config watching is active.

        Returns:
            True if watching is active.
        """
        return self._watching


# Global config manager instance
_global_config_manager: Optional["ConfigManager"] = None


def get_config_manager() -> "ConfigManager":
    """Get global config manager instance.
    
    Returns:
        Global ConfigManager instance.
    """
    global _global_config_manager
    if _global_config_manager is None:
        _global_config_manager = ConfigManager()
    return _global_config_manager
