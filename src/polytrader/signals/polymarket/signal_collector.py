"""
Signal collector for unified signals system.

Collects signals from all available sources:
- Whale activity (FactorCalculator)
- Insider risk (IntelligenceAnalyzer)
- Orderbook microstructure (OrderbookAnalyzer)
- Market intelligence (IntelligenceAnalyzer)
- Strategy signals (existing strategies)
- Price momentum (signal_generator)

Reuses existing analyzers and handles missing data gracefully.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database

# Type checking imports
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
    from polytrader.data.intelligence.analyzer import IntelligenceAnalyzer
    from polytrader.analytics.factors.factor_calculator import FactorCalculator

logger = get_logger(__name__)


class SignalCollector:
    """Collects signals from all available sources.
    
    DESIGN PRINCIPLES:
    - Reuses existing analyzers (no duplication)
    - Handles missing data gracefully
    - Circuit breakers for slow sources (500ms timeout per source)
    - Caches results (5-minute TTL via existing cache system)
    - Parallel collection for performance
    """
    
    def __init__(
        self,
        database: Database,
        orderbook_analyzer: Optional["OrderbookAnalyzer"] = None,
        intelligence_analyzer: Optional["IntelligenceAnalyzer"] = None,
        cache: Optional[Any] = None,
    ):
        """Initialize signal collector.
        
        Args:
            database: Database instance.
            orderbook_analyzer: Optional OrderbookAnalyzer instance.
            intelligence_analyzer: Optional IntelligenceAnalyzer instance.
            cache: Optional cache instance.
        """
        self.database = database
        self.orderbook_analyzer = orderbook_analyzer
        self.intelligence_analyzer = intelligence_analyzer
        self.cache = cache
        self.logger = get_logger(__name__)
        
        # Circuit breaker: timeout for each individual source
        # Increased from 200ms to 500ms to reduce missed signals on slower DB queries
        self.source_timeout_ms = 500
    
    async def collect_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Dict[str, Any]:
        """Collect all available signals for market/outcome.
        
        Collects signals in parallel with individual timeouts.
        Returns only successfully collected signals.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Dictionary of source_id → signal data for all available sources.
        """
        self.logger.debug(
            "collecting_signals",
            market_id=market_id,
            outcome_id=outcome_id,
        )
        
        signals = {}
        
        # Collect in parallel with individual timeouts
        # Note: insider_risk removed from fusion - conflicts with fresh_wallet_activity
        # (insider_risk = avoid, fresh_wallet = follow). Strategies can still access
        # insider_risk data via IntelligenceAnalyzer directly.
        tasks = [
            self._with_timeout(
                self._collect_whale_signals(market_id, outcome_id),
                "whale_net_flow"
            ),
            self._with_timeout(
                self._collect_orderbook_signals(market_id, outcome_id),
                "orderbook_imbalance"
            ),
            self._with_timeout(
                self._collect_intelligence_signals(market_id, outcome_id),
                "market_intelligence"
            ),
            self._with_timeout(
                self._collect_strategy_signals(market_id, outcome_id),
                "strategy_signals"
            ),
            self._with_timeout(
                self._collect_momentum_signals(market_id, outcome_id),
                "price_momentum"
            ),
            self._with_timeout(
                self._collect_fresh_wallet_signals(market_id, outcome_id),
                "fresh_wallet_activity"
            ),
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        source_ids = [
            "whale_net_flow",
            "orderbook_imbalance",
            "market_intelligence",
            "strategy_signals",
            "price_momentum",
            "fresh_wallet_activity",
        ]
        
        for source_id, result in zip(source_ids, results):
            if isinstance(result, Exception):
                self.logger.warning(
                    "signal_collection_failed",
                    source=source_id,
                    error=str(result),
                )
                continue
            
            if result is not None:
                signals[source_id] = result
        
        self.logger.info(
            "signals_collected",
            market_id=market_id,
            sources_collected=len(signals),
            total_sources=len(source_ids),
        )
        
        return signals
    
    async def _with_timeout(
        self,
        coro,
        source_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Wrap coroutine with timeout (circuit breaker).
        
        Args:
            coro: Coroutine to execute.
            source_id: Source identifier for logging.
            
        Returns:
            Result or None if timeout.
        """
        try:
            return await asyncio.wait_for(
                coro,
                timeout=self.source_timeout_ms / 1000
            )
        except asyncio.TimeoutError:
            self.logger.warning(
                "signal_collection_timeout",
                source=source_id,
                timeout_ms=self.source_timeout_ms,
            )
            return None
    
    async def _collect_whale_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Extract whale signals from FactorCalculator.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Whale signal data or None if unavailable.
        """
        try:
            import asyncio
            from polytrader.analytics.factors.factor_calculator import FactorCalculator
            from polytrader.data.storage import MarketRepository
            
            # Use sync session with asyncio.to_thread
            def _get_whale_factors():
                with self.database.session() as session:
                    calc = FactorCalculator(session)
                    
                    # Get market
                    market_repo = MarketRepository(session)
                    market = market_repo.get(market_id)
                    
                    if not market:
                        return None
                    
                    # Calculate factors (includes whale factors)
                    return calc.calculate_factors(
                        market=market,
                        outcome_id=outcome_id,
                        include_phase2_factors=True,
                    )
            
            # Run in thread to avoid blocking
            factors = await asyncio.to_thread(_get_whale_factors)
            
            if not factors:
                return None
                
            # Extract whale-related signals
            # Combine multiple whale factors into a single score
            whale_activity = factors.whale_activity_factor or 0.0
            smart_money = factors.smart_money_factor or 0.0
            sentiment_divergence = factors.sentiment_divergence_factor or 0.0
            
            # Weighted combination: activity is primary, others support
            combined_score = (
                whale_activity * 0.5 +
                smart_money * 0.3 +
                sentiment_divergence * 0.2
            )
            
            whale_signal = {
                "score": combined_score,
                "components": {
                    "whale_activity": whale_activity,
                    "smart_money": smart_money,
                    "sentiment_divergence": sentiment_divergence,
                },
                # age_seconds: 0.0 means freshly calculated factors.
                # Note: The underlying whale data may be up to 7 days old (factor_calculator.py),
                # but factors are computed fresh. If age_seconds > 0 is provided in the future,
                # the fusion engine will apply time decay (5% per day).
                "age_seconds": 0.0,
                "timestamp": datetime.utcnow(),
            }
            
            return whale_signal
                
        except Exception as e:
            self.logger.error("whale_signal_collection_failed", error=str(e))
            return None
    
    async def _collect_insider_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Extract insider risk signals from IntelligenceAnalyzer.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Insider signal data or None if unavailable.
        """
        try:
            if not self.intelligence_analyzer:
                return None
            
            # Get market intelligence (includes insider risk)
            intelligence = await self.intelligence_analyzer._analyze_market(market_id)
            
            if not intelligence or not intelligence.insider_risk:
                return None
            
            insider_risk = intelligence.insider_risk
            
            # Convert risk level to signal score
            # High risk = negative signal (avoid), Low risk = neutral/positive
            risk_map = {
                "critical": -0.9,
                "high": -0.6,
                "medium": -0.3,
                "low": 0.0,
            }
            
            score = risk_map.get(insider_risk.risk_level, 0.0)
            
            # Calculate age from timestamp
            age_seconds = (datetime.utcnow() - insider_risk.timestamp).total_seconds()
            
            insider_signal = {
                "score": score,
                "risk_level": insider_risk.risk_level,
                "confidence": insider_risk.confidence,
                "suspicious_count": insider_risk.suspicious_trader_count,
                "age_seconds": age_seconds,
                "timestamp": insider_risk.timestamp,
            }
            
            return insider_signal
            
        except Exception as e:
            self.logger.error("insider_signal_collection_failed", error=str(e))
            return None
    
    async def _collect_orderbook_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Extract orderbook signals from OrderbookAnalyzer.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Orderbook signal data or None if unavailable.
        """
        try:
            if not self.orderbook_analyzer:
                # Create one if not provided
                from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
                self.orderbook_analyzer = OrderbookAnalyzer(database=self.database)
            
            # Get comprehensive orderbook signals
            orderbook_signals = self.orderbook_analyzer.analyze_order_book(
                market_id=market_id,
                outcome_id=outcome_id,
            )
            
            if not orderbook_signals:
                return None
            
            # Calculate age from timestamp
            age_seconds = (datetime.utcnow() - orderbook_signals.timestamp).total_seconds()
            
            # Use the combined signal_strength directly
            orderbook_signal = {
                "score": orderbook_signals.signal_strength,
                "confidence": orderbook_signals.confidence,
                "components": {
                    "imbalance_ratio": orderbook_signals.imbalance_ratio,
                    "net_flow": orderbook_signals.net_flow,
                    "informed_score": orderbook_signals.informed_score,
                },
                "age_seconds": age_seconds,
                "timestamp": orderbook_signals.timestamp,
            }
            
            return orderbook_signal
            
        except Exception as e:
            self.logger.error("orderbook_signal_collection_failed", error=str(e))
            return None
    
    async def _collect_intelligence_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Extract market intelligence signals from IntelligenceAnalyzer.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Intelligence signal data or None if unavailable.
        """
        try:
            if not self.intelligence_analyzer:
                return None
            
            # Get market intelligence
            intelligence = await self.intelligence_analyzer._analyze_market(market_id)
            
            if not intelligence:
                return None
            
            # Use quality_score as primary signal
            # High quality = positive signal (more tradeable)
            score = (intelligence.quality_score - 0.5) * 2  # Normalize to -1 to 1
            
            # Calculate age
            age_seconds = (datetime.utcnow() - intelligence.last_updated).total_seconds()
            
            intelligence_signal = {
                "score": score,
                "quality_score": intelligence.quality_score,
                "efficiency_score": intelligence.efficiency_score,
                "components": {
                    "liquidity": intelligence.liquidity_score,
                    "efficiency": intelligence.efficiency_score,
                    "volatility": intelligence.volatility,
                },
                "age_seconds": age_seconds,
                "timestamp": intelligence.last_updated,
            }
            
            return intelligence_signal
            
        except Exception as e:
            self.logger.error("intelligence_signal_collection_failed", error=str(e))
            return None
    
    async def _collect_strategy_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Collect signals from existing strategies.
        
        Reads recent strategy results from database to avoid re-running strategies.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Strategy signal data or None if unavailable.
        """
        try:
            from sqlalchemy import text
            
            # Query recent strategy results for this market/outcome
            async with self.database.async_session() as session:
                result = await session.execute(
                    text("""
                        SELECT 
                            strategy_name,
                            confidence,
                            metadata,
                            timestamp
                        FROM strategy_results
                        WHERE market_id = :market_id
                        AND timestamp > NOW() - INTERVAL '5 minutes'
                        ORDER BY timestamp DESC
                        LIMIT 10
                    """),
                    {"market_id": market_id}
                )
                
                rows = result.fetchall()
                
                if not rows:
                    return None
                
                # Calculate consensus metrics
                avg_confidence = sum(row[1] for row in rows if row[1]) / len(rows)
                most_recent_timestamp = rows[0][3] if rows else datetime.utcnow()
                
                # Calculate age
                age_seconds = (datetime.utcnow() - most_recent_timestamp).total_seconds()
                
                # Simple consensus: average confidence acts as score
                # Positive confidence = bullish, higher is better
                consensus_score = (avg_confidence - 0.5) * 2  # Normalize to [-1, 1]
                
                strategy_signal = {
                    "score": consensus_score,
                    "confidence": avg_confidence,
                    "num_strategies": len(rows),
                    "age_seconds": age_seconds,
                    "timestamp": most_recent_timestamp,
                }
                
                return strategy_signal
        
        except Exception as e:
            self.logger.error("strategy_signal_collection_failed", error=str(e))
            return None
    
    async def _collect_momentum_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Extract price momentum signals from signal_generator.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Momentum signal data or None if unavailable.
        """
        try:
            from polytrader.signals.polymarket.signal_generator import PolymarketSignalGenerator
            
            # Create signal generator
            generator = PolymarketSignalGenerator(database=self.database)
            
            # Generate momentum signal
            signal = generator.generate_momentum_signal(
                market_id=market_id,
                outcome_id=outcome_id,
                lookback_periods=10,
                min_momentum=0.02,
            )
            
            if not signal:
                return None
            
            # Convert Signal to unified format
            # Signal direction: LONG = positive, SHORT = negative
            score = signal.strength if signal.direction.value > 0 else -signal.strength
            
            # Calculate age
            age_seconds = (datetime.utcnow() - signal.timestamp).total_seconds()
            
            momentum_signal = {
                "score": score,
                "strength": signal.strength,
                "direction": "BUY" if signal.direction.value > 0 else "SELL",
                "metadata": signal.metadata,
                "age_seconds": age_seconds,
                "timestamp": signal.timestamp,
            }
            
            return momentum_signal
            
        except Exception as e:
            self.logger.error("momentum_signal_collection_failed", error=str(e))
            return None
    
    async def _collect_fresh_wallet_signals(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Collect fresh wallet activity signals.
        
        Queries fresh_wallet_alerts and insider_trading_signals tables
        for recent fresh wallet activity on this market.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            
        Returns:
            Fresh wallet signal data or None if unavailable.
        """
        try:
            from sqlalchemy import text
            
            async with self.database.async_session() as session:
                # First check insider_trading_signals for active fresh wallet signals
                signal_result = await session.execute(
                    text("""
                        SELECT 
                            id,
                            direction,
                            strength,
                            confidence,
                            fresh_wallet_score,
                            expected_edge,
                            suggested_position_pct,
                            generated_at,
                            expires_at
                        FROM insider_trading_signals
                        WHERE market_id = :market_id
                          AND source_type = 'fresh_wallet'
                          AND status = 'active'
                          AND (expires_at IS NULL OR expires_at > NOW())
                        ORDER BY strength DESC, generated_at DESC
                        LIMIT 1
                    """),
                    {"market_id": market_id}
                )
                
                signal_row = signal_result.fetchone()
                
                if signal_row:
                    # Calculate age
                    age_seconds = (datetime.utcnow() - signal_row.generated_at).total_seconds()
                    
                    # Score is positive for BUY, negative for SELL
                    score = float(signal_row.strength or 0.5)
                    if signal_row.direction == "SELL":
                        score = -score
                    
                    return {
                        "score": score,
                        "strength": float(signal_row.strength or 0.5),
                        "confidence": float(signal_row.confidence or 0.5),
                        "direction": signal_row.direction,
                        "fresh_wallet_score": float(signal_row.fresh_wallet_score) if signal_row.fresh_wallet_score else None,
                        "expected_edge": float(signal_row.expected_edge) if signal_row.expected_edge else 0.05,
                        "suggested_position_pct": float(signal_row.suggested_position_pct) if signal_row.suggested_position_pct else 0.02,
                        "signal_id": signal_row.id,
                        "age_seconds": age_seconds,
                        "timestamp": signal_row.generated_at,
                    }
                
                # If no active signal, check recent alerts
                alert_result = await session.execute(
                    text("""
                        SELECT 
                            id,
                            suspicion_score,
                            confidence,
                            trade_size_usd,
                            trade_price,
                            alert_type,
                            created_at
                        FROM fresh_wallet_alerts
                        WHERE market_id = :market_id
                          AND created_at > NOW() - INTERVAL '24 hours'
                          AND suspicion_score >= 0.5
                        ORDER BY suspicion_score DESC, created_at DESC
                        LIMIT 1
                    """),
                    {"market_id": market_id}
                )
                
                alert_row = alert_result.fetchone()
                
                if alert_row:
                    # Calculate age
                    age_seconds = (datetime.utcnow() - alert_row.created_at).total_seconds()
                    
                    # Determine direction from price (>0.5 = bullish)
                    trade_price = float(alert_row.trade_price) if alert_row.trade_price else 0.5
                    direction = "BUY" if trade_price > 0.5 else "SELL"
                    
                    # Score is positive for BUY, negative for SELL
                    score = float(alert_row.suspicion_score or 0.5)
                    if direction == "SELL":
                        score = -score
                    
                    return {
                        "score": score,
                        "strength": float(alert_row.suspicion_score or 0.5),
                        "confidence": float(alert_row.confidence or 0.5),
                        "direction": direction,
                        "alert_type": alert_row.alert_type,
                        "trade_size_usd": float(alert_row.trade_size_usd) if alert_row.trade_size_usd else None,
                        "alert_id": alert_row.id,
                        "age_seconds": age_seconds,
                        "timestamp": alert_row.created_at,
                    }
                
                return None
                
        except Exception as e:
            self.logger.error("fresh_wallet_signal_collection_failed", error=str(e))
            return None
