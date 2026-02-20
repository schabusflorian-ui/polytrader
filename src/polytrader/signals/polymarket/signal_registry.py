"""
Signal source registry for unified signals system.

This module maintains the central registry of all available signal sources,
their metadata, base weights, and reliability scores.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SignalSourceMetadata:
    """Metadata for a signal source.
    
    Defines characteristics of each signal source including:
    - Base weight (FIXED for first 30 days)
    - Expected latency
    - Reliability score (to be calibrated from production data)
    - Required data dependencies
    - Time-to-live (how long signals stay fresh)
    """
    
    source_id: str
    """Unique identifier for this signal source."""
    
    name: str
    """Human-readable name."""
    
    category: str
    """Category: 'market_intelligence', 'microstructure', 'whale', 'technical', 'strategy'."""
    
    weight: float
    """Base weight in signal fusion (FIXED for 30 days)."""
    
    latency_ms: int
    """Typical calculation time in milliseconds."""
    
    reliability: float
    """Historical reliability score [0.0, 1.0] - PLACEHOLDER, will be calibrated."""
    
    required_data: List[str]
    """List of required data sources (e.g., 'orderbook', 'whale_positions')."""
    
    ttl_seconds: int
    """Time-to-live in seconds - how long signal stays fresh."""
    
    enabled: bool = True
    """Whether this source is currently enabled."""
    
    description: str = ""
    """Optional description of what this source does."""


class SignalRegistry:
    """Central registry of all signal sources.
    
    This registry:
    - Defines all available signal sources
    - Maintains CONSERVATIVE initial weights (will not change for 30 days)
    - Tracks reliability scores (placeholders initially, calibrated from production)
    - Handles signal source availability
    
    IMPORTANT: Weights are FIXED for the first 30 days of deployment.
    After validation, AdaptiveWeightingEngine can adjust them.
    """
    
    # CONSERVATIVE INITIAL WEIGHTS (sum to 1.0)
    # These are FIXED and will NOT change during initial 30-day validation period
    # Updated 2026-02: Added fresh_wallet_activity source, redistributed weights
    SOURCES: Dict[str, SignalSourceMetadata] = {
        "whale_net_flow": SignalSourceMetadata(
            source_id="whale_net_flow",
            name="Whale Net Flow",
            category="whale",
            weight=0.14,  # FIXED - moderate weight
            latency_ms=100,
            reliability=0.75,  # PLACEHOLDER - will measure in production
            required_data=["whale_positions"],
            ttl_seconds=3600,  # 1 hour (whale data updates slowly)
            description="Net buying/selling by whale traders",
        ),
        "insider_risk": SignalSourceMetadata(
            source_id="insider_risk",
            name="Insider Risk Score",
            category="intelligence",
            weight=0.09,  # FIXED - lower weight (needs validation)
            latency_ms=150,
            reliability=0.70,  # PLACEHOLDER
            required_data=["trader_profiles"],
            ttl_seconds=1800,  # 30 minutes
            description="Insider trading risk assessment",
            # DISABLED: Conflicts with fresh_wallet_activity (follow vs avoid insiders)
            # Strategies can still access insider_risk via IntelligenceAnalyzer directly
            enabled=False,
        ),
        "orderbook_imbalance": SignalSourceMetadata(
            source_id="orderbook_imbalance",
            name="Orderbook Imbalance",
            category="microstructure",
            weight=0.18,  # FIXED - highest weight (most reliable)
            latency_ms=50,
            reliability=0.80,  # PLACEHOLDER
            required_data=["orderbook"],
            ttl_seconds=60,  # 1 minute (real-time)
            description="Bid/ask imbalance and order flow pressure",
        ),
        "smart_money_factor": SignalSourceMetadata(
            source_id="smart_money_factor",
            name="Smart Money Factor",
            category="whale",
            weight=0.14,  # FIXED
            latency_ms=100,
            reliability=0.75,  # PLACEHOLDER
            required_data=["trader_history"],
            ttl_seconds=3600,  # 1 hour
            description="Smart money positioning and momentum",
        ),
        "market_intelligence": SignalSourceMetadata(
            source_id="market_intelligence",
            name="Market Quality Score",
            category="intelligence",
            weight=0.09,  # FIXED
            latency_ms=200,
            reliability=0.65,  # PLACEHOLDER
            required_data=["market_history"],
            ttl_seconds=600,  # 10 minutes
            description="Market quality and efficiency assessment",
        ),
        "strategy_signals": SignalSourceMetadata(
            source_id="strategy_signals",
            name="Strategy Consensus",
            category="strategy",
            weight=0.18,  # FIXED - equal to orderbook
            latency_ms=100,
            reliability=0.70,  # PLACEHOLDER
            required_data=["ohlcv", "market"],
            ttl_seconds=300,  # 5 minutes
            description="Consensus from existing strategy signals",
        ),
        "price_momentum": SignalSourceMetadata(
            source_id="price_momentum",
            name="Price Momentum",
            category="technical",
            weight=0.08,  # FIXED
            latency_ms=50,
            reliability=0.65,  # PLACEHOLDER
            required_data=["ohlcv"],
            ttl_seconds=300,  # 5 minutes
            description="Price trend and momentum indicators",
        ),
        "fresh_wallet_activity": SignalSourceMetadata(
            source_id="fresh_wallet_activity",
            name="Fresh Wallet Activity",
            category="intelligence",
            weight=0.19,  # FIXED - increased from 0.10 (absorbed insider_risk weight)
            latency_ms=100,
            reliability=0.70,  # PLACEHOLDER - needs validation
            required_data=["trader_profiles", "fresh_wallet_alerts"],
            ttl_seconds=1800,  # 30 minutes
            description="Fresh wallet large trades indicating potential insider activity (FOLLOW mode)",
        ),
        # NOTE: Sentiment excluded - user will implement separately
    }
    
    @classmethod
    def get_source(cls, source_id: str) -> Optional[SignalSourceMetadata]:
        """Get metadata for a specific signal source.
        
        Args:
            source_id: Source identifier.
            
        Returns:
            SignalSourceMetadata if found, None otherwise.
        """
        return cls.SOURCES.get(source_id)
    
    @classmethod
    def get_enabled_sources(cls) -> Dict[str, SignalSourceMetadata]:
        """Get all enabled signal sources.
        
        Returns:
            Dictionary of enabled sources.
        """
        return {
            source_id: metadata
            for source_id, metadata in cls.SOURCES.items()
            if metadata.enabled
        }
    
    @classmethod
    def get_base_weights(cls) -> Dict[str, float]:
        """Get base weights for all enabled sources.
        
        Returns:
            Dictionary of source_id → weight.
        """
        return {
            source_id: metadata.weight
            for source_id, metadata in cls.get_enabled_sources().items()
        }
    
    @classmethod
    def get_sources_by_category(cls, category: str) -> Dict[str, SignalSourceMetadata]:
        """Get all sources in a specific category.
        
        Args:
            category: Category to filter by.
            
        Returns:
            Dictionary of sources in category.
        """
        return {
            source_id: metadata
            for source_id, metadata in cls.get_enabled_sources().items()
            if metadata.category == category
        }
    
    @classmethod
    def validate_weights(cls) -> bool:
        """Validate that weights sum to approximately 1.0.
        
        Returns:
            True if weights are valid.
        """
        total_weight = sum(
            metadata.weight
            for metadata in cls.get_enabled_sources().values()
        )
        
        # Allow 1% tolerance
        is_valid = abs(total_weight - 1.0) < 0.01
        
        if not is_valid:
            logger.warning(
                "signal_source_weights_invalid",
                total_weight=total_weight,
                expected=1.0,
            )
        
        return is_valid
    
    @classmethod
    def get_regime_weights(
        cls,
        regime: Optional[str] = None,
    ) -> Dict[str, float]:
        """Get regime-specific weights for signal sources.
        
        Different market regimes may favor different signal sources.
        For example:
        - Trending markets: favor momentum signals
        - Mean-reverting markets: favor orderbook signals
        - Volatile markets: reduce all weights, increase caution
        
        NOTE: This is DISABLED for first 30 days. Returns base weights.
        After validation period, this can be enabled with regime-specific tuning.
        
        Args:
            regime: Market regime ('trending', 'mean_reverting', 'volatile', None).
            
        Returns:
            Dictionary of adjusted weights.
        """
        # For first 30 days, always return base weights
        # TODO: Enable after validation period
        base_weights = cls.get_base_weights()
        
        if regime is None:
            return base_weights
        
        # Regime-specific adjustments (DISABLED - returns base weights)
        # Future implementation:
        # if regime == "trending":
        #     # Boost momentum, reduce mean-reversion signals
        #     weights = base_weights.copy()
        #     weights["price_momentum"] *= 1.2
        #     weights["orderbook_imbalance"] *= 0.9
        #     # Renormalize...
        #     return weights
        
        return base_weights
    
    @classmethod
    def enable_source(cls, source_id: str) -> bool:
        """Enable a signal source.
        
        Args:
            source_id: Source to enable.
            
        Returns:
            True if successful.
        """
        source = cls.get_source(source_id)
        if source:
            source.enabled = True
            logger.info("signal_source_enabled", source_id=source_id)
            return True
        return False
    
    @classmethod
    def disable_source(cls, source_id: str) -> bool:
        """Disable a signal source.
        
        Args:
            source_id: Source to disable.
            
        Returns:
            True if successful.
        """
        source = cls.get_source(source_id)
        if source:
            source.enabled = False
            logger.info("signal_source_disabled", source_id=source_id)
            return True
        return False
    
    @classmethod
    def update_reliability(cls, source_id: str, reliability: float) -> bool:
        """Update reliability score for a source.
        
        This should be called by SignalValidator after calculating
        historical performance metrics.
        
        Args:
            source_id: Source to update.
            reliability: New reliability score [0.0, 1.0].
            
        Returns:
            True if successful.
        """
        source = cls.get_source(source_id)
        if source and 0.0 <= reliability <= 1.0:
            old_reliability = source.reliability
            source.reliability = reliability
            logger.info(
                "signal_source_reliability_updated",
                source_id=source_id,
                old=old_reliability,
                new=reliability,
            )
            return True
        return False
    
    @classmethod
    def list_all_sources(cls) -> List[str]:
        """Get list of all source IDs.
        
        Returns:
            List of source IDs.
        """
        return list(cls.SOURCES.keys())
    
    @classmethod
    def get_total_latency_estimate(cls) -> int:
        """Estimate total latency for collecting all signals.
        
        Assumes parallel collection with circuit breakers.
        Returns max latency + overhead.
        
        Returns:
            Estimated latency in milliseconds.
        """
        enabled_sources = cls.get_enabled_sources()
        if not enabled_sources:
            return 0
        
        # Max latency (parallel execution)
        max_latency = max(
            source.latency_ms
            for source in enabled_sources.values()
        )
        
        # Add overhead for fusion logic, explanation generation, etc.
        overhead_ms = 100
        
        return max_latency + overhead_ms


# Validate weights on module import
if not SignalRegistry.validate_weights():
    logger.error(
        "signal_registry_initialization_failed",
        message="Signal source weights do not sum to 1.0",
    )
