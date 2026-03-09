"""
Insider Signal Strategy - Trades based on detected insider activity.

This strategy uses the EnhancedInsiderDetector to identify markets where
potential insider trading is detected. It generates signals to follow
the insider's direction with appropriate position sizing and risk management.

**Key Insight**: Fresh wallets making large bets, coordinated wallet clusters,
and volume anomalies often precede major price moves. Following these patterns
can capture significant edge (~85% accuracy target based on Polysights data).

**Risk Management**:
- Conservative position sizing (1-5% of portfolio)
- Strict stop losses (50% of position value)
- Time-based exits (72h default)
- False positive filtering to avoid bots/arbs/MMs

**Configuration**:
- Thresholds can be configured via config/insider_strategy_thresholds.yaml
- Different source types (fresh_wallet, cluster, etc.) have different thresholds
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)

# Default config path
DEFAULT_CONFIG_PATH = Path(__file__).parents[4] / "config" / "insider_strategy_thresholds.yaml"


def load_threshold_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load threshold configuration from YAML file.
    
    Args:
        config_path: Path to config file (defaults to config/insider_strategy_thresholds.yaml)
        
    Returns:
        Configuration dictionary
    """
    path = config_path or DEFAULT_CONFIG_PATH
    
    if path.exists():
        try:
            with open(path, "r") as f:
                config = yaml.safe_load(f)
                logger.info("insider_strategy_config_loaded", path=str(path))
                return config or {}
        except Exception as e:
            logger.warning("insider_strategy_config_load_failed", error=str(e))
    
    return {}


class InsiderSignalStrategy(BaseStrategy):
    """
    Strategy that trades based on insider detection signals.

    Signal Logic:
    1. Check for active insider trading signals in the database
    2. Validate signal hasn't expired
    3. Check market liquidity is sufficient
    4. Generate signal in direction of insider activity
    5. Apply conservative position sizing

    Parameters:
    - min_signal_strength: Minimum strength for trading (default: 0.6)
    - min_confidence: Minimum confidence level (default: 0.5)
    - max_fp_probability: Maximum acceptable false positive rate (default: 0.25)
    - max_position_pct: Maximum position size as % of portfolio (default: 0.05)
    - min_liquidity_usd: Minimum market liquidity to trade (default: 10000)
    """

    # Class variable to track initialization logging (log once per process)
    _initialization_logged = False

    # Class-level shared signal cache — populated by preload_signals() from trade planner,
    # shared across all per-market instances so we query the DB once per planning cycle.
    _shared_signal_cache: dict[str, dict] = {}
    _shared_cache_timestamp: Optional[datetime] = None

    # Diagnostic accumulator — tracks analyze() calls for debugging.
    # Reset by preload_signals(), read by trade planner after signal generation.
    _analyze_trace: list[dict] = []

    def __init__(
        self,
        session: Optional[AsyncSession] = None,
        min_signal_strength: float = 0.6,
        min_confidence: float = 0.5,
        max_fp_probability: float = 0.25,
        max_position_pct: float = 0.05,
        min_liquidity_usd: float = 10000,
        default_time_horizon_hours: float = 72,
        config_path: Optional[Path] = None,
    ):
        """Initialize Insider Signal Strategy.

        Args:
            session: Database session for querying signals
            min_signal_strength: Minimum signal strength to trade
            min_confidence: Minimum confidence level
            max_fp_probability: Maximum false positive probability
            max_position_pct: Maximum position as % of portfolio
            min_liquidity_usd: Minimum market liquidity
            default_time_horizon_hours: Default time horizon for signals in hours
            config_path: Path to threshold config file
        """
        self._name = "insider_signal"
        self._version = "1.1.0"  # Bumped version for config support
        self.description = "Trades based on detected insider activity patterns"
        
        self.session = session
        
        # Load configuration from file
        self._config = load_threshold_config(config_path)
        
        # Get default thresholds (can be overridden by source-type specific config)
        default_config = self._config.get("default", {})
        
        # Set thresholds (config file takes precedence, then kwargs, then hardcoded defaults)
        self.min_signal_strength = default_config.get("min_signal_strength", min_signal_strength)
        self.min_confidence = default_config.get("min_confidence", min_confidence)
        self.max_fp_probability = default_config.get("max_false_positive_probability", max_fp_probability)
        self.max_position_pct = default_config.get("max_position_pct", max_position_pct)
        self.min_liquidity_usd = default_config.get("min_liquidity_usd", min_liquidity_usd)
        self.default_time_horizon_hours = default_config.get("default_time_horizon_hours", default_time_horizon_hours)
        
        # Source-type specific configurations
        self._source_configs = {
            "fresh_wallet": self._config.get("fresh_wallet", {}),
            "cluster": self._config.get("cluster", {}),
            "volume_anomaly": self._config.get("volume_anomaly", {}),
            "timing_pattern": self._config.get("timing_pattern", {}),
            "combined": self._config.get("combined", {}),
        }
        
        # Global risk limits
        self._global_limits = self._config.get("global_risk_limits", {})
        
        # Paper trading mode (more conservative)
        # Check both PAPER_TRADING (standard) and PAPER_TRADING_MODE (legacy) for compatibility
        self._paper_trading_config = self._config.get("paper_trading", {})
        self._paper_trading_mode = (
            os.environ.get("PAPER_TRADING", "").lower() == "true"
            or os.environ.get("PAPER_TRADING_MODE", "").lower() == "true"
        )
        
        # Cache for active signals (refreshed periodically)
        self._signal_cache: dict = {}
        self._cache_timestamp: Optional[datetime] = None
        self._cache_ttl_seconds = 30  # Reduced from 60s for faster signal pickup

        # Log initialization only once per process (not per market)
        if not InsiderSignalStrategy._initialization_logged:
            logger.info(
                "insider_signal_strategy_initialized",
                version=self._version,
                min_strength=self.min_signal_strength,
                min_confidence=self.min_confidence,
                paper_trading=self._paper_trading_mode,
            )
            InsiderSignalStrategy._initialization_logged = True
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return self._name
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return self._version
    
    def _get_thresholds_for_source(self, source_type: Optional[str]) -> Dict[str, Any]:
        """Get thresholds specific to a signal source type.
        
        Args:
            source_type: The signal source type (fresh_wallet, cluster, etc.)
            
        Returns:
            Dictionary of thresholds to use
        """
        # Get source-specific config or use defaults
        source_config = self._source_configs.get(source_type or "", {})
        
        # Merge with defaults (source-specific takes precedence)
        thresholds = {
            "min_signal_strength": source_config.get("min_signal_strength", self.min_signal_strength),
            "min_confidence": source_config.get("min_confidence", self.min_confidence),
            "max_fp_probability": source_config.get("max_false_positive_probability", self.max_fp_probability),
            "max_position_pct": source_config.get("max_position_pct", self.max_position_pct),
            "min_liquidity_usd": source_config.get("min_liquidity_usd", self.min_liquidity_usd),
            "time_horizon_hours": source_config.get("default_time_horizon_hours", 72),
            "stop_loss_pct": source_config.get("stop_loss_pct", 0.50),
            "take_profit_pct": source_config.get("take_profit_pct", 0.80),
        }
        
        # Apply paper trading scaling if enabled
        if self._paper_trading_mode:
            scale = self._paper_trading_config.get("position_scale", 0.5)
            thresholds["max_position_pct"] *= scale
            
            # Check if this source type is disabled in paper trading
            disabled_sources = self._paper_trading_config.get("disabled_source_types", [])
            if source_type in disabled_sources:
                thresholds["disabled"] = True
        
        return thresholds
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for insider signal opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with signals.
        """
        # Check if we have an active insider signal for this market
        cls = type(self)
        cache_age = None
        if cls._shared_cache_timestamp:
            cache_age = round((datetime.now(timezone.utc) - cls._shared_cache_timestamp).total_seconds(), 1)

        insider_signal = self._get_insider_signal_for_market(market.id)

        if not insider_signal:
            cls._analyze_trace.append({
                "market_id": market.id,
                "result": "no_cache_hit",
                "cache_size": len(cls._shared_signal_cache),
                "cache_age_s": cache_age,
                "in_cache": market.id in cls._shared_signal_cache,
            })
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason="No active insider signal for this market",
                metadata={"market_id": market.id},
            )

        # Get source-type-specific thresholds
        source_type = insider_signal.get("source_type", "default")
        thresholds = self._get_thresholds_for_source(source_type)

        # Pre-compute all gate checks for diagnostics
        signal_strength = insider_signal.get("strength", 0)
        signal_confidence = insider_signal.get("confidence", 0)
        fp_prob = insider_signal.get("false_positive_probability", 1)
        min_liquidity = thresholds["min_liquidity_usd"]
        expires_at = insider_signal.get("expires_at")
        is_expired = expires_at and datetime.now(timezone.utc) > expires_at

        # Determine which gate blocks (if any)
        rejection_reason = None
        if thresholds.get("disabled"):
            rejection_reason = f"disabled:{source_type}"
        elif signal_strength < thresholds["min_signal_strength"]:
            rejection_reason = f"strength:{signal_strength:.2f}<{thresholds['min_signal_strength']:.2f}"
        elif signal_confidence < thresholds["min_confidence"]:
            rejection_reason = f"confidence:{signal_confidence:.2f}<{thresholds['min_confidence']:.2f}"
        elif fp_prob > thresholds["max_fp_probability"]:
            rejection_reason = f"fp:{fp_prob:.2f}>{thresholds['max_fp_probability']:.2f}"
        elif market.liquidity and market.liquidity < min_liquidity:
            rejection_reason = f"liquidity:{market.liquidity}<{min_liquidity}"
        elif is_expired:
            rejection_reason = "expired"

        cls._analyze_trace.append({
            "market_id": market.id,
            "result": "rejected" if rejection_reason else "gates_passed",
            "rejection": rejection_reason,
            "source_type": source_type,
            "strength": signal_strength,
            "confidence": signal_confidence,
            "fp_prob": fp_prob,
            "liquidity": float(market.liquidity) if market.liquidity else None,
            "min_liquidity": min_liquidity,
            "paper_trading": self._paper_trading_mode,
            "outcomes_count": len(market_data.all_outcomes) if market_data.all_outcomes else 0,
        })

        # Apply gate checks
        if thresholds.get("disabled"):
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason=f"Source type {source_type} disabled in current mode",
                metadata={"market_id": market.id, "source_type": source_type},
            )

        if signal_strength < thresholds["min_signal_strength"]:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason=f"Signal strength too low for {source_type}: {signal_strength:.2f} < {thresholds['min_signal_strength']:.2f}",
                metadata={"market_id": market.id, "source_type": source_type},
            )

        if signal_confidence < thresholds["min_confidence"]:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason=f"Signal confidence too low for {source_type}: {signal_confidence:.2f} < {thresholds['min_confidence']:.2f}",
                metadata={"market_id": market.id, "source_type": source_type},
            )

        if fp_prob > thresholds["max_fp_probability"]:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason=f"FP probability too high for {source_type}: {fp_prob:.2f} > {thresholds['max_fp_probability']:.2f}",
                metadata={"market_id": market.id, "source_type": source_type},
            )

        # Check market liquidity
        if market.liquidity and market.liquidity < min_liquidity:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason=f"Market liquidity too low for {source_type}: {market.liquidity} < {min_liquidity}",
                metadata={"market_id": market.id, "source_type": source_type},
            )

        # Check signal hasn't expired
        if is_expired:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason="Insider signal has expired",
                metadata={"market_id": market.id},
            )
        
        # Determine direction
        direction_str = insider_signal.get("direction", "BUY")
        direction = SignalDirection.LONG if direction_str == "BUY" else SignalDirection.SHORT
        
        # Find the target outcome
        # NOTE: market.outcomes is always None (not loaded by _db_to_domain).
        # Use market_data.all_outcomes which IS populated from DB.
        outcome_id = insider_signal.get("outcome_id")
        target_outcome = None
        outcomes = market_data.all_outcomes or market.outcomes or []

        if outcome_id and outcomes:
            for outcome in outcomes:
                if outcome.id == outcome_id:
                    target_outcome = outcome
                    break

        if not target_outcome and outcomes:
            # Default to first outcome for LONG, second for SHORT
            if direction == SignalDirection.LONG:
                target_outcome = outcomes[0]
            elif len(outcomes) > 1:
                target_outcome = outcomes[1]
            else:
                target_outcome = outcomes[0]
        
        if not target_outcome:
            cls._analyze_trace.append({
                "market_id": market.id,
                "result": "no_outcome",
                "outcomes_from_market_data": len(market_data.all_outcomes) if market_data.all_outcomes else 0,
                "outcomes_from_market": len(market.outcomes) if market.outcomes else 0,
                "insider_outcome_id": outcome_id,
            })
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason="No valid outcome found",
                metadata={"market_id": market.id},
            )
        
        # Calculate confidence based on multiple factors
        base_confidence = insider_signal.get("strength", 0.5) * insider_signal.get("confidence", 0.5)
        
        # Adjust confidence based on signal components
        if insider_signal.get("fresh_wallet_score"):
            base_confidence *= (1 + float(insider_signal.get("fresh_wallet_score", 0)) * 0.2)
        if insider_signal.get("cluster_score"):
            base_confidence *= (1 + float(insider_signal.get("cluster_score", 0)) * 0.1)
        
        # Cap confidence at 1.0
        confidence = min(base_confidence, 1.0)
        
        # Calculate expected edge
        expected_edge = insider_signal.get("expected_edge", 0.05)
        
        # Calculate position size (use source-specific max)
        position_pct = insider_signal.get("suggested_position_pct", 0.02)
        position_pct = min(float(position_pct), thresholds["max_position_pct"])
        
        # Get source-specific time horizon
        time_horizon_hours = insider_signal.get("time_horizon_hours") or thresholds["time_horizon_hours"]
        
        # Get current price
        current_price = float(target_outcome.price) if target_outcome.price else 0.5
        
        # Determine urgency based on signal quality
        # HIGH: High-confidence + high-strength (fast-path aggressive execution)
        # MEDIUM: Moderate confidence (balanced execution)
        # LOW: Lower confidence (patient execution, minimize slippage)
        if signal_confidence >= 0.7 and signal_strength >= 0.6:
            urgency = "HIGH"
        elif signal_confidence >= 0.5 and signal_strength >= 0.4:
            urgency = "MEDIUM"
        else:
            urgency = "LOW"

        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=target_outcome.id,
            direction=direction,
            strength=confidence,
            source=self.name,
            timestamp=datetime.now(timezone.utc),
            metadata={
                "source_type": source_type,
                "signal_id": insider_signal.get("id"),
                "urgency": urgency,  # For fast-path execution
                "fresh_wallet_score": insider_signal.get("fresh_wallet_score"),
                "cluster_score": insider_signal.get("cluster_score"),
                "volume_anomaly_score": insider_signal.get("volume_anomaly_score"),
                "timing_score": insider_signal.get("timing_score"),
                "position_pct": position_pct,
                "insider_strength": signal_strength,
                "insider_confidence": signal_confidence,
                "edge": str(expected_edge),
                "entry_price": str(current_price),
                "take_profit_price": str(insider_signal.get("take_profit_price", current_price + 0.1)),
                "stop_price": str(insider_signal.get("stop_loss_price", max(current_price - 0.1, 0.05))),
                "strategy_version": self.version,
                "ttl_hours": str(time_horizon_hours),
                "threshold_min_strength": thresholds["min_signal_strength"],
                "threshold_min_confidence": thresholds["min_confidence"],
                "threshold_max_position_pct": thresholds["max_position_pct"],
                "fair_value": str(self.estimate_fair_value(current_price, direction, confidence)),
            }
        )
        
        # Record successful signal creation in trace
        cls._analyze_trace.append({
            "market_id": market.id,
            "result": "signal_created",
            "outcome_id": target_outcome.id,
            "direction": direction.name,
            "strength": confidence,
            "source_type": source_type,
        })

        # Build result
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "insider_signal_active": True,
                "signal_strength": insider_signal.get("strength"),
                "signal_confidence": insider_signal.get("confidence"),
                "source_type": insider_signal.get("source_type"),
            },
            metadata={
                "expected_edge": expected_edge,
                "position_pct": position_pct,
                "time_horizon_hours": time_horizon_hours,
                "fp_probability": fp_prob,
                "source_type": source_type,
                "paper_trading_mode": self._paper_trading_mode,
            },
            timestamp=datetime.now(timezone.utc),
        )
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> List[RiskControl]:
        """Define risk controls for insider signal positions.
        
        Insider signals use:
        - Tighter stop loss (50% of position value, or ~15% price move)
        - Conservative take profit (80% of expected edge)
        - Time-based exit (72h default)
        
        Args:
            signal: The signal that triggered the position.
            position_id: ID of the position.
            entry_price: Entry price.
            
        Returns:
            List of risk controls.
        """
        controls = []
        
        # Get parameters from signal metadata
        time_horizon = signal.metadata.get("time_horizon_hours", 72) if signal.metadata else 72
        
        # Stop loss - tighter than default for insider signals
        # Use 15% price drop as stop (represents ~30-50% position loss)
        stop_loss_pct = -0.50  # 50% loss trigger
        
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=stop_loss_pct,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "insider_conservative",
                "reason": "Insider signal stop loss"
            }
        ))
        
        # Take profit - conservative based on expected edge
        take_profit_pct = 0.80  # 80% gain target (most insider bets win big)
        
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=take_profit_pct,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "insider_conservative",
                "reason": "Insider signal take profit"
            }
        ))
        
        # Time-based exit - close position after time_horizon if not resolved
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TIME_EXIT,
            trigger_time=datetime.now(timezone.utc) + timedelta(hours=time_horizon),
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "insider_conservative",
                "reason": f"Insider signal time exit ({time_horizon}h)"
            }
        ))
        
        return controls
    
    def _get_insider_signal_for_market(self, market_id: str) -> Optional[dict]:
        """Get active insider signal for a market from shared class-level cache.

        The cache is populated by preload_signals() called from the trade planner
        before each planning cycle. Falls back to instance cache for testing.

        Args:
            market_id: Market ID

        Returns:
            Signal dict or None
        """
        # Use class-level shared cache (populated by trade planner each cycle)
        cls = type(self)
        if cls._shared_cache_timestamp:
            age = (datetime.now(timezone.utc) - cls._shared_cache_timestamp).total_seconds()
            if age < self._cache_ttl_seconds:
                return cls._shared_signal_cache.get(market_id)

        # Fall back to instance cache (for testing / set_signal_cache)
        if self._cache_timestamp:
            return self._signal_cache.get(market_id)

        return None
    
    async def refresh_signal_cache(self) -> None:
        """Refresh the insider signal cache from database.
        
        This should be called periodically by a background task.
        """
        if not self.session:
            logger.warning("no_session_for_signal_cache")
            return
        
        query = text("""
            SELECT 
                id,
                source_type,
                market_id,
                outcome_id,
                market_question,
                direction,
                strength,
                confidence,
                expected_edge,
                fresh_wallet_score,
                cluster_score,
                volume_anomaly_score,
                timing_score,
                category_accuracy_score,
                false_positive_probability,
                liquidity_risk,
                suggested_position_pct,
                entry_price_target,
                take_profit_price,
                stop_loss_price,
                time_horizon_hours,
                expires_at
            FROM insider_trading_signals
            WHERE status = 'active'
              AND (expires_at IS NULL OR expires_at > NOW())
            ORDER BY strength DESC, confidence DESC
        """)
        
        try:
            result = await self.session.execute(query)
            
            new_cache = {}
            for row in result.fetchall():
                new_cache[row.market_id] = {
                    "id": row.id,
                    "source_type": row.source_type,
                    "market_id": row.market_id,
                    "outcome_id": row.outcome_id,
                    "market_question": row.market_question,
                    "direction": row.direction,
                    "strength": float(row.strength) if row.strength else 0,
                    "confidence": float(row.confidence) if row.confidence else 0,
                    "expected_edge": float(row.expected_edge) if row.expected_edge else 0.05,
                    "fresh_wallet_score": float(row.fresh_wallet_score) if row.fresh_wallet_score else None,
                    "cluster_score": float(row.cluster_score) if row.cluster_score else None,
                    "volume_anomaly_score": float(row.volume_anomaly_score) if row.volume_anomaly_score else None,
                    "timing_score": float(row.timing_score) if row.timing_score else None,
                    "category_accuracy_score": float(row.category_accuracy_score) if row.category_accuracy_score else None,
                    "false_positive_probability": float(row.false_positive_probability) if row.false_positive_probability else 0.15,
                    "liquidity_risk": float(row.liquidity_risk) if row.liquidity_risk else 0,
                    "suggested_position_pct": float(row.suggested_position_pct) if row.suggested_position_pct else 0.02,
                    "entry_price_target": float(row.entry_price_target) if row.entry_price_target else None,
                    "take_profit_price": float(row.take_profit_price) if row.take_profit_price else None,
                    "stop_loss_price": float(row.stop_loss_price) if row.stop_loss_price else None,
                    "time_horizon_hours": row.time_horizon_hours or 72,
                    "expires_at": row.expires_at,
                }
            
            self._signal_cache = new_cache
            self._cache_timestamp = datetime.now(timezone.utc)
            
            logger.info(
                "insider_signal_cache_refreshed",
                signal_count=len(new_cache)
            )
            
        except Exception as e:
            # CRITICAL: Rollback the session to clear aborted transaction state
            # Without this, the session is poisoned and all subsequent queries fail
            # with "current transaction is aborted, commands ignored"
            try:
                await self.session.rollback()
            except (RuntimeError, AttributeError, ConnectionError):
                pass  # Session may already be closed or invalid
            logger.error("refresh_signal_cache_failed", error=str(e))
    
    @classmethod
    def preload_signals(cls, signals: dict[str, dict]) -> None:
        """Preload the class-level shared signal cache.

        Called by the trade planner before each planning cycle so all
        per-market strategy instances share the same signal data without
        each instance needing a DB session.

        Args:
            signals: Dict mapping market_id to signal dict
        """
        cls._shared_signal_cache = signals
        cls._shared_cache_timestamp = datetime.now(timezone.utc)
        cls._analyze_trace = []  # Reset trace for new cycle
        logger.info(
            "insider_signal_cache_preloaded",
            signal_count=len(signals),
            market_ids=list(signals.keys())[:10],
        )

    def set_signal_cache(self, signals: dict) -> None:
        """Set instance-level signal cache (for testing or manual updates).

        Args:
            signals: Dict mapping market_id to signal dict
        """
        self._signal_cache = signals
        self._cache_timestamp = datetime.now(timezone.utc)


# Convenience function to create strategy with database session
def create_insider_signal_strategy(
    session: AsyncSession,
    **kwargs
) -> InsiderSignalStrategy:
    """Create an InsiderSignalStrategy with database session.
    
    Args:
        session: Database session
        **kwargs: Additional strategy parameters
        
    Returns:
        Configured InsiderSignalStrategy
    """
    return InsiderSignalStrategy(session=session, **kwargs)
