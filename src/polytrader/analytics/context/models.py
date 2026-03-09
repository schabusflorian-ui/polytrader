"""
Market Context Data Models.

Defines the unified data structures for market context that combines:
- Factor scores
- Calculated metrics
- Exploitability metrics

These models are designed to be:
- Serializable to/from database
- Compatible with StrategyContext
- Efficient for caching
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


class ContextCalculationTier(Enum):
    """Calculation frequency tier.
    
    Tier 1: High-frequency (every 15 min) - Top 100 markets by volume
    Tier 2: Standard (every 60 min) - All active markets
    Tier 3: Low-frequency (daily) - All markets including inactive
    """
    HIGH_FREQ = 1
    STANDARD = 2
    LOW_FREQ = 3


@dataclass
class CascadeInfo:
    """Information cascade detection results."""
    
    active: bool = False
    direction: Optional[str] = None  # "BUY" or "SELL"
    stage: Optional[str] = None  # "EARLY", "MIDDLE", "LATE", "EXHAUSTED"
    confidence: float = 0.0
    reversal_probability: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "active": self.active,
            "direction": self.direction,
            "stage": self.stage,
            "confidence": self.confidence,
            "reversal_probability": self.reversal_probability,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CascadeInfo":
        return cls(
            active=data.get("active", False),
            direction=data.get("direction"),
            stage=data.get("stage"),
            confidence=data.get("confidence", 0.0),
            reversal_probability=data.get("reversal_probability", 0.0),
        )


@dataclass
class BiasInfo:
    """Individual bias scores."""
    
    flb_score: float = 0.0  # Favorite-longshot bias
    recency_score: float = 0.0  # Recency/overreaction
    herding_intensity: float = 0.0  # Herding behavior
    anchoring_score: float = 0.0  # Anchoring to round numbers
    dominant_bias: Optional[str] = None  # "flb", "recency", "herding", "anchoring"
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "flb_score": self.flb_score,
            "recency_score": self.recency_score,
            "herding_intensity": self.herding_intensity,
            "anchoring_score": self.anchoring_score,
            "dominant_bias": self.dominant_bias,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BiasInfo":
        return cls(
            flb_score=data.get("flb_score", 0.0),
            recency_score=data.get("recency_score", 0.0),
            herding_intensity=data.get("herding_intensity", 0.0),
            anchoring_score=data.get("anchoring_score", 0.0),
            dominant_bias=data.get("dominant_bias"),
        )


@dataclass
class FactorScores:
    """Factor scores from the factor calculation system."""
    
    # Core factors
    liquidity_factor: Optional[float] = None
    volume_factor: Optional[float] = None
    time_to_close_factor: Optional[float] = None
    momentum_factor: Optional[float] = None
    volatility_factor: Optional[float] = None
    
    # Category factors
    category_politics: float = 0.0
    category_crypto: float = 0.0
    category_sports: float = 0.0
    
    # Trading behavior factors
    smart_money_factor: Optional[float] = None
    whale_activity_factor: Optional[float] = None
    market_profitability_factor: Optional[float] = None
    
    # Quality factors
    quality_factor: Optional[float] = None
    manipulation_risk_factor: Optional[float] = None
    
    # Flow factors
    flow_imbalance_factor: Optional[float] = None
    orderbook_pressure_factor: Optional[float] = None
    
    # Sharp money factors
    steam_move_factor: Optional[float] = None
    reverse_line_factor: Optional[float] = None
    
    # Professional whale factors
    sentiment_divergence_factor: Optional[float] = None
    crowding_risk_factor: Optional[float] = None
    smart_money_momentum_factor: Optional[float] = None
    tier_performance_factor: Optional[float] = None
    
    # Microstructure factors
    price_impact_asymmetry: Optional[float] = None
    effective_spread: Optional[float] = None
    toxicity_score: Optional[float] = None
    
    # Competitive intelligence factors (Agent 22)
    strategy_concentration_hhi: Optional[float] = None  # Herfindahl-Hirschman Index (0-1); higher = more crowded

    # Percentiles and composites
    liquidity_percentile: Optional[float] = None
    volume_percentile: Optional[float] = None
    momentum_percentile: Optional[float] = None
    composite_score: Optional[float] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FactorScores":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class CalculatedMetrics:
    """Calculated trading metrics."""
    
    # Value metrics
    implied_probability: Optional[float] = None
    true_probability_estimate: Optional[float] = None
    edge: Optional[float] = None
    value_ratio: Optional[float] = None
    mispricing_score: Optional[float] = None
    
    # Risk metrics
    kelly_fraction: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    var_95: Optional[float] = None
    max_drawdown: Optional[float] = None
    
    # Efficiency metrics
    information_ratio: Optional[float] = None
    price_discovery_speed: Optional[float] = None
    
    # Resolution metrics
    calibration_accuracy: Optional[float] = None
    days_to_resolution: Optional[int] = None
    resolution_confidence: Optional[float] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CalculatedMetrics":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class ExploitabilityInfo:
    """Exploitability metrics from bias and cascade detection."""
    
    # Overall scores
    exploitability_score: float = 0.0  # 0-100
    bias_score: float = 0.0  # 0-1
    
    # Cascade info
    cascade: CascadeInfo = field(default_factory=CascadeInfo)
    
    # Bias breakdown
    biases: BiasInfo = field(default_factory=BiasInfo)
    
    # Risk metrics
    squeeze_risk: float = 0.0
    crowding_risk: float = 0.0
    
    # Participant quality
    smart_money_pct: Optional[float] = None
    retail_pct: Optional[float] = None
    
    # Recommended strategies
    recommended_strategies: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "exploitability_score": self.exploitability_score,
            "bias_score": self.bias_score,
            "cascade": self.cascade.to_dict(),
            "biases": self.biases.to_dict(),
            "squeeze_risk": self.squeeze_risk,
            "crowding_risk": self.crowding_risk,
            "smart_money_pct": self.smart_money_pct,
            "retail_pct": self.retail_pct,
            "recommended_strategies": self.recommended_strategies,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ExploitabilityInfo":
        return cls(
            exploitability_score=data.get("exploitability_score", 0.0),
            bias_score=data.get("bias_score", 0.0),
            cascade=CascadeInfo.from_dict(data.get("cascade", {})),
            biases=BiasInfo.from_dict(data.get("biases", {})),
            squeeze_risk=data.get("squeeze_risk", 0.0),
            crowding_risk=data.get("crowding_risk", 0.0),
            smart_money_pct=data.get("smart_money_pct"),
            retail_pct=data.get("retail_pct"),
            recommended_strategies=data.get("recommended_strategies", []),
        )


@dataclass
class MarketContext:
    """
    Unified market context combining all contextual information.
    
    This is the main data structure passed to strategies and stored
    in the database. It provides a complete picture of a market's
    characteristics for trading decisions.
    
    Usage:
        # In a strategy
        context = strategy_context.market_context
        
        # Check exploitability
        if context.exploitability.exploitability_score > 60:
            # High exploitability market
            pass
        
        # Check cascade
        if context.exploitability.cascade.active:
            if context.exploitability.cascade.stage == "EXHAUSTED":
                # Fade the cascade
                pass
        
        # Use factor scores
        if context.factors.smart_money_factor > 0.7:
            # Smart money is present
            pass
        
        # Use calculated metrics
        if context.metrics.edge > 0.03 and context.metrics.kelly_fraction > 0.05:
            # Attractive trading opportunity
            pass
    """
    
    market_id: str
    outcome_id: Optional[str] = None
    calculated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    # Sub-components
    factors: FactorScores = field(default_factory=FactorScores)
    metrics: CalculatedMetrics = field(default_factory=CalculatedMetrics)
    exploitability: ExploitabilityInfo = field(default_factory=ExploitabilityInfo)
    
    # Composite scores
    trade_quality_score: Optional[float] = None  # 0-100
    risk_adjusted_opportunity: Optional[float] = None
    
    # Metadata
    calculation_tier: ContextCalculationTier = ContextCalculationTier.STANDARD
    calculation_version: str = "1.0.0"
    data_quality_flags: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for database storage."""
        return {
            "market_id": self.market_id,
            "outcome_id": self.outcome_id,
            "calculated_at": self.calculated_at.isoformat() if self.calculated_at else None,
            "factors": self.factors.to_dict(),
            "metrics": self.metrics.to_dict(),
            "exploitability": self.exploitability.to_dict(),
            "trade_quality_score": self.trade_quality_score,
            "risk_adjusted_opportunity": self.risk_adjusted_opportunity,
            "calculation_tier": self.calculation_tier.value,
            "calculation_version": self.calculation_version,
            "data_quality_flags": self.data_quality_flags,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MarketContext":
        """Deserialize from dictionary."""
        calculated_at = data.get("calculated_at")
        if isinstance(calculated_at, str):
            calculated_at = datetime.fromisoformat(calculated_at)
        elif calculated_at is None:
            calculated_at = datetime.now(timezone.utc)
        
        tier_value = data.get("calculation_tier", 2)
        if isinstance(tier_value, int):
            calculation_tier = ContextCalculationTier(tier_value)
        else:
            calculation_tier = ContextCalculationTier.STANDARD
        
        return cls(
            market_id=data["market_id"],
            outcome_id=data.get("outcome_id"),
            calculated_at=calculated_at,
            factors=FactorScores.from_dict(data.get("factors", {})),
            metrics=CalculatedMetrics.from_dict(data.get("metrics", {})),
            exploitability=ExploitabilityInfo.from_dict(data.get("exploitability", {})),
            trade_quality_score=data.get("trade_quality_score"),
            risk_adjusted_opportunity=data.get("risk_adjusted_opportunity"),
            calculation_tier=calculation_tier,
            calculation_version=data.get("calculation_version", "1.0.0"),
            data_quality_flags=data.get("data_quality_flags", {}),
        )
    
    @classmethod
    def from_db_row(cls, row: Any) -> "MarketContext":
        """Create from database row."""
        # Handle SQLAlchemy row or dict
        if hasattr(row, "_asdict"):
            data = row._asdict()
        elif hasattr(row, "_mapping"):
            data = dict(row._mapping)
        elif hasattr(row, "__dict__"):
            data = {k: v for k, v in row.__dict__.items() if not k.startswith("_")}
        elif isinstance(row, dict):
            data = row
        else:
            data = dict(row)
        
        return cls(
            market_id=data["market_id"],
            outcome_id=data.get("outcome_id"),
            calculated_at=data.get("calculated_at", datetime.now(timezone.utc)),
            factors=FactorScores(
                liquidity_factor=data.get("liquidity_factor"),
                volume_factor=data.get("volume_factor"),
                time_to_close_factor=data.get("time_to_close_factor"),
                momentum_factor=data.get("momentum_factor"),
                volatility_factor=data.get("volatility_factor"),
                category_politics=data.get("category_politics", 0.0),
                category_crypto=data.get("category_crypto", 0.0),
                category_sports=data.get("category_sports", 0.0),
                smart_money_factor=data.get("smart_money_factor"),
                whale_activity_factor=data.get("whale_activity_factor"),
                market_profitability_factor=data.get("market_profitability_factor"),
                quality_factor=data.get("quality_factor"),
                manipulation_risk_factor=data.get("manipulation_risk_factor"),
                flow_imbalance_factor=data.get("flow_imbalance_factor"),
                orderbook_pressure_factor=data.get("orderbook_pressure_factor"),
                steam_move_factor=data.get("steam_move_factor"),
                reverse_line_factor=data.get("reverse_line_factor"),
                sentiment_divergence_factor=data.get("sentiment_divergence_factor"),
                crowding_risk_factor=data.get("crowding_risk_factor"),
                smart_money_momentum_factor=data.get("smart_money_momentum_factor"),
                tier_performance_factor=data.get("tier_performance_factor"),
                price_impact_asymmetry=data.get("price_impact_asymmetry"),
                effective_spread=data.get("effective_spread"),
                toxicity_score=data.get("toxicity_score"),
                liquidity_percentile=data.get("liquidity_percentile"),
                volume_percentile=data.get("volume_percentile"),
                momentum_percentile=data.get("momentum_percentile"),
                composite_score=data.get("composite_factor_score"),
            ),
            metrics=CalculatedMetrics(
                implied_probability=data.get("implied_probability"),
                true_probability_estimate=data.get("true_probability_estimate"),
                edge=data.get("edge"),
                value_ratio=data.get("value_ratio"),
                mispricing_score=data.get("mispricing_score"),
                kelly_fraction=data.get("kelly_fraction"),
                sharpe_ratio=data.get("sharpe_ratio"),
                sortino_ratio=data.get("sortino_ratio"),
                var_95=data.get("var_95"),
                max_drawdown=data.get("max_drawdown"),
                information_ratio=data.get("information_ratio"),
                price_discovery_speed=data.get("price_discovery_speed"),
                calibration_accuracy=data.get("calibration_accuracy"),
                days_to_resolution=data.get("days_to_resolution"),
                resolution_confidence=data.get("resolution_confidence"),
            ),
            exploitability=ExploitabilityInfo(
                exploitability_score=data.get("exploitability_score", 0.0),
                bias_score=data.get("bias_score", 0.0),
                cascade=CascadeInfo(
                    active=data.get("cascade_active", False),
                    direction=data.get("cascade_direction"),
                    stage=data.get("cascade_stage"),
                    confidence=data.get("cascade_confidence", 0.0),
                    reversal_probability=data.get("cascade_reversal_prob", 0.0),
                ),
                biases=BiasInfo(
                    flb_score=data.get("flb_score", 0.0),
                    recency_score=data.get("recency_bias_score", 0.0),
                    herding_intensity=data.get("herding_intensity", 0.0),
                    anchoring_score=data.get("anchoring_score", 0.0),
                    dominant_bias=data.get("dominant_bias"),
                ),
                squeeze_risk=data.get("squeeze_risk", 0.0),
                crowding_risk=data.get("crowding_risk", 0.0),
                smart_money_pct=data.get("smart_money_pct"),
                retail_pct=data.get("retail_pct"),
            ),
            trade_quality_score=data.get("trade_quality_score"),
            risk_adjusted_opportunity=data.get("risk_adjusted_opportunity"),
            calculation_tier=ContextCalculationTier(data.get("calculation_tier", 2)),
            calculation_version=data.get("calculation_version", "1.0.0"),
            data_quality_flags=data.get("data_quality_flags") or {},
        )
    
    def is_high_quality(self) -> bool:
        """Check if this context has high data quality."""
        return len(self.data_quality_flags) == 0 or all(
            not v for v in self.data_quality_flags.values()
        )
    
    def has_cascade(self) -> bool:
        """Check if there's an active cascade."""
        return self.exploitability.cascade.active
    
    def is_exploitable(self, min_score: float = 50.0) -> bool:
        """Check if market is exploitable above threshold."""
        return self.exploitability.exploitability_score >= min_score
    
    def has_edge(self, min_edge: float = 0.02) -> bool:
        """Check if there's sufficient edge."""
        return self.metrics.edge is not None and self.metrics.edge >= min_edge
    
    def get_recommended_action(self) -> Optional[str]:
        """Get recommended action based on cascade stage."""
        if not self.has_cascade():
            return None
        
        stage = self.exploitability.cascade.stage
        if stage == "EARLY":
            return "FOLLOW"
        elif stage == "EXHAUSTED":
            return "FADE"
        else:
            return "WAIT"
