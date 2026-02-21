"""
OrderBook Integration Mixin for Agent 01 Strategies.

Provides order book analysis capabilities to enhance signal quality.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
from polytrader.data.storage import get_database

logger = get_logger(__name__)


class OrderbookIntegrationMixin:
    """Mixin to add orderbook analysis to strategies.
    
    Usage:
        class MyStrategy(BaseStrategy, OrderbookIntegrationMixin):
            def __init__(self):
                self.init_orderbook_analyzer()
            
            def analyze(self, market, market_data, context):
                # ... strategy logic ...
                
                # Check orderbook before generating signal
                if self.should_skip_by_orderbook(market.id, outcome.id):
                    continue
                
                # Adjust confidence based on orderbook
                confidence = self.adjust_confidence_by_orderbook(
                    confidence,
                    market.id,
                    outcome.id,
                    signal_direction,
                )
    """
    
    def init_orderbook_analyzer(self):
        """Initialize orderbook analyzer.
        
        Call this in strategy __init__.
        """
        try:
            self.orderbook_analyzer = OrderbookAnalyzer(database=get_database())
            self._orderbook_enabled = True
            sampled_debug(logger, "orderbook_analyzer_initialized")
        except Exception as e:
            logger.warning(
                "failed_to_initialize_orderbook_analyzer",
                error=str(e),
            )
            self.orderbook_analyzer = None
            self._orderbook_enabled = False
    
    def should_skip_by_orderbook(
        self,
        market_id: str,
        outcome_id: str,
        max_spread_pct: float = 2.0,
        min_depth_usd: float = 500.0,
    ) -> bool:
        """Check if order should be skipped based on orderbook conditions.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            max_spread_pct: Maximum acceptable spread as ratio of midpoint.
                Default 2.0 (200%) to accommodate extreme price markets (1-5 cents)
                where spread naturally exceeds midpoint. For mid-priced markets,
                this still filters out truly illiquid ones.
            min_depth_usd: Minimum depth required (default $500).
        
        Returns:
            True if signal should be skipped.
        """
        if not self._orderbook_enabled or not self.orderbook_analyzer:
            return False
        
        try:
            # Get latest orderbook snapshot
            snapshot = self._get_latest_orderbook(market_id, outcome_id)
            
            if not snapshot:
                return False  # No orderbook data, don't skip
            
            # Check 1: Spread too wide
            if snapshot.spread and snapshot.midpoint:
                spread_pct = float(snapshot.spread) / float(snapshot.midpoint)
                if spread_pct > max_spread_pct:
                    logger.debug(
                        "skipping_wide_spread",
                        market_id=market_id,
                        spread_pct=spread_pct,
                        max_allowed=max_spread_pct,
                    )
                    return True
            
            # Check 2: Insufficient depth
            if snapshot.total_depth:
                if float(snapshot.total_depth) < min_depth_usd:
                    logger.debug(
                        "skipping_low_depth",
                        market_id=market_id,
                        depth=float(snapshot.total_depth),
                        min_required=min_depth_usd,
                    )
                    return True
            
            return False
            
        except Exception as e:
            logger.warning(
                "orderbook_check_failed",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )
            return False
    
    def adjust_confidence_by_orderbook(
        self,
        base_confidence: float,
        market_id: str,
        outcome_id: str,
        signal_direction: str,
    ) -> float:
        """Adjust confidence based on orderbook signals.
        
        Args:
            base_confidence: Base confidence score (0-1).
            market_id: Market ID.
            outcome_id: Outcome ID.
            signal_direction: "LONG" or "SHORT".
        
        Returns:
            Adjusted confidence score (0-1).
        """
        if not self._orderbook_enabled or not self.orderbook_analyzer:
            return base_confidence
        
        try:
            snapshot = self._get_latest_orderbook(market_id, outcome_id)
            
            if not snapshot or not snapshot.imbalance_ratio:
                return base_confidence
            
            imbalance = float(snapshot.imbalance_ratio)
            
            # Strong imbalance in our direction -> boost confidence
            if signal_direction == "LONG" and imbalance > 2.0:
                # More bids than asks -> supports long
                adjustment = min(1.2, 1.0 + (imbalance - 2.0) * 0.05)
                adjusted = base_confidence * adjustment
                
                logger.debug(
                    "orderbook_confidence_boost",
                    direction=signal_direction,
                    imbalance=imbalance,
                    original_conf=base_confidence,
                    adjusted_conf=adjusted,
                )
                
                return min(1.0, adjusted)
            
            elif signal_direction == "SHORT" and imbalance < 0.5:
                # More asks than bids -> supports short
                adjustment = min(1.2, 1.0 + (0.5 - imbalance) * 0.1)
                adjusted = base_confidence * adjustment
                
                logger.debug(
                    "orderbook_confidence_boost",
                    direction=signal_direction,
                    imbalance=imbalance,
                    original_conf=base_confidence,
                    adjusted_conf=adjusted,
                )
                
                return min(1.0, adjusted)
            
            # Imbalance against our direction -> reduce confidence
            elif signal_direction == "LONG" and imbalance < 0.5:
                adjustment = max(0.8, 1.0 - (0.5 - imbalance) * 0.2)
                adjusted = base_confidence * adjustment
                
                logger.debug(
                    "orderbook_confidence_penalty",
                    direction=signal_direction,
                    imbalance=imbalance,
                    original_conf=base_confidence,
                    adjusted_conf=adjusted,
                )
                
                return adjusted
            
            elif signal_direction == "SHORT" and imbalance > 2.0:
                adjustment = max(0.8, 1.0 - (imbalance - 2.0) * 0.1)
                adjusted = base_confidence * adjustment
                
                logger.debug(
                    "orderbook_confidence_penalty",
                    direction=signal_direction,
                    imbalance=imbalance,
                    original_conf=base_confidence,
                    adjusted_conf=adjusted,
                )
                
                return adjusted
            
            return base_confidence
            
        except Exception as e:
            logger.warning(
                "orderbook_confidence_adjustment_failed",
                market_id=market_id,
                error=str(e),
            )
            return base_confidence
    
    def _get_latest_orderbook(self, market_id: str, outcome_id: str):
        """Get latest orderbook snapshot.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            OrderbookSnapshot domain object or None.
        """
        try:
            with self.orderbook_analyzer.database.session() as session:
                from polytrader.data.storage.models import OrderbookSnapshotModel
                from polytrader.core.models_polymarket import OrderbookSnapshot
                from sqlalchemy import desc

                snapshot = session.query(OrderbookSnapshotModel).filter(
                    OrderbookSnapshotModel.market_id == market_id,
                    OrderbookSnapshotModel.outcome_id == outcome_id,
                ).order_by(
                    desc(OrderbookSnapshotModel.timestamp)
                ).first()

                if snapshot:
                    # Convert ORM model to domain object to prevent
                    # DetachedInstanceError after session closes
                    return OrderbookSnapshot(
                        id=snapshot.id,
                        market_id=snapshot.market_id,
                        outcome_id=snapshot.outcome_id,
                        timestamp=snapshot.timestamp,
                        best_bid_price=snapshot.best_bid_price,
                        best_bid_size=snapshot.best_bid_size,
                        best_ask_price=snapshot.best_ask_price,
                        best_ask_size=snapshot.best_ask_size,
                        midpoint=snapshot.midpoint,
                        spread=snapshot.spread,
                    )

                return None

        except Exception as e:
            logger.warning(
                "failed_to_get_orderbook",
                market_id=market_id,
                outcome_id=outcome_id,
                error=str(e),
            )
            return None
