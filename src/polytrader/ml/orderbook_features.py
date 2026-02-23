"""
Orderbook feature extraction for Agent 01 strategies.

Wraps OrderbookAnalyzer to provide simple feature extraction
for strategy decision-making.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer

logger = get_logger(__name__)


class OrderbookFeatures:
    """Extract orderbook features for strategies.
    
    Provides a simple interface to get orderbook metrics
    that can be used in strategy logic.
    """
    
    def __init__(self):
        """Initialize orderbook feature extractor."""
        try:
            self.analyzer = OrderbookAnalyzer()
        except Exception as e:
            logger.warning("failed_to_initialize_orderbook_analyzer", error=str(e))
            self.analyzer = None
    
    def extract(
        self,
        market_id: str,
        outcome_id: str,
        current_price: float,
    ) -> dict:
        """Extract orderbook features for an outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_price: Current market price.
        
        Returns:
            Dictionary of orderbook features:
            - spread: Bid-ask spread (0-1)
            - spread_pct: Spread as percentage
            - imbalance: Buy/sell imbalance ratio
            - buy_pressure: Buy-side pressure score (0-1)
            - sell_pressure: Sell-side pressure score (0-1)
            - depth_quality: Overall depth quality (0-1)
            - has_whale_orders: Boolean flag
            - execution_risk: Risk score (0-1, lower is better)
        """
        # Default features (no orderbook data)
        features = {
            "spread": None,
            "spread_pct": None,
            "imbalance": None,
            "buy_pressure": 0.5,
            "sell_pressure": 0.5,
            "depth_quality": 0.5,
            "has_whale_orders": False,
            "execution_risk": 0.5,
        }
        
        if not self.analyzer:
            return features
        
        try:
            # Get orderbook snapshot
            snapshot = self.analyzer.get_snapshot(market_id, outcome_id)
            
            if not snapshot or not snapshot.bids or not snapshot.asks:
                return features
            
            # Calculate spread
            best_bid = max(snapshot.bids, key=lambda x: x.price).price if snapshot.bids else Decimal("0")
            best_ask = min(snapshot.asks, key=lambda x: x.price).price if snapshot.asks else Decimal("1")
            
            spread = float(best_ask - best_bid)
            features["spread"] = spread
            features["spread_pct"] = (spread / current_price) * 100 if current_price > 0 else None
            
            # Calculate imbalance
            total_bid_size = sum(float(bid.size) for bid in snapshot.bids)
            total_ask_size = sum(float(ask.size) for ask in snapshot.asks)
            
            if total_ask_size > 0:
                features["imbalance"] = total_bid_size / total_ask_size
            
            # Calculate pressure
            if total_bid_size + total_ask_size > 0:
                features["buy_pressure"] = total_bid_size / (total_bid_size + total_ask_size)
                features["sell_pressure"] = total_ask_size / (total_bid_size + total_ask_size)
            
            # Detect whale orders
            large_threshold = 1000.0  # $1000+
            features["has_whale_orders"] = any(
                float(order.size) >= large_threshold
                for order in snapshot.bids + snapshot.asks
            )
            
            # Calculate depth quality
            # High quality = tight spread + balanced + deep
            spread_score = max(0.0, 1.0 - (spread / 0.1))  # Normalize to 0.1
            balance_score = 1.0 - abs(features["buy_pressure"] - 0.5) * 2
            depth_score = min(1.0, (total_bid_size + total_ask_size) / 10000.0)
            
            features["depth_quality"] = (spread_score * 0.4 + balance_score * 0.3 + depth_score * 0.3)
            
            # Calculate execution risk
            # High risk = wide spread + imbalanced + thin
            features["execution_risk"] = 1.0 - features["depth_quality"]
            
        except Exception as e:
            logger.warning(
                "orderbook_feature_extraction_failed",
                error=str(e),
                market_id=market_id,
                outcome_id=outcome_id,
            )
        
        return features
    
    def get_execution_quality_score(
        self,
        market_id: str,
        outcome_id: str,
        current_price: float,
    ) -> float:
        """Get overall execution quality score.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_price: Current price.
        
        Returns:
            Quality score (0-1, higher is better).
        """
        features = self.extract(market_id, outcome_id, current_price)
        return features.get("depth_quality", 0.5)
    
    def should_avoid_execution(
        self,
        market_id: str,
        outcome_id: str,
        current_price: float,
        max_spread_pct: float = 5.0,
        max_execution_risk: float = 0.8,
    ) -> tuple[bool, str]:
        """Check if execution should be avoided due to poor orderbook.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            current_price: Current price.
            max_spread_pct: Maximum acceptable spread percentage.
            max_execution_risk: Maximum acceptable execution risk.
        
        Returns:
            Tuple of (should_avoid, reason).
        """
        features = self.extract(market_id, outcome_id, current_price)
        
        # Check spread
        if features["spread_pct"] is not None and features["spread_pct"] > max_spread_pct:
            return True, f"spread_too_wide_{features['spread_pct']:.2f}pct"
        
        # Check execution risk
        if features["execution_risk"] > max_execution_risk:
            return True, f"execution_risk_high_{features['execution_risk']:.2f}"
        
        return False, ""
