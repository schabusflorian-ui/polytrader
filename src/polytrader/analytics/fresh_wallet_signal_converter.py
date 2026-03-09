"""
Fresh Wallet Signal Converter.

Converts fresh_wallet_alerts into insider_trading_signals that can be
consumed by the InsiderSignalStrategy for actual trading.

This bridges the gap between the real-time detection system (NewTraderDetector,
FreshWalletAlerter) and the trading strategy layer.

Usage:
    converter = FreshWalletSignalConverter(session)
    
    # Convert pending alerts to signals
    signals_created = await converter.convert_pending_alerts()
    
    # Or run continuously
    await converter.run()
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, List, Dict, Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ConversionConfig:
    """Configuration for signal conversion."""
    
    # Minimum thresholds to convert - calibrated to actual market
    min_suspicion_score: float = 0.55  # Slightly lower to catch more
    min_confidence: float = 0.45
    min_trade_size_usd: Decimal = Decimal("500")  # Match alerter threshold
    
    # Position sizing (conservative)
    base_position_pct: float = 0.01  # 1% base
    max_position_pct: float = 0.03   # 3% max
    position_scale_factor: float = 2.0  # Scale with suspicion score
    
    # Risk parameters
    default_time_horizon_hours: int = 48
    stop_loss_pct: float = 0.50  # 50% stop loss
    take_profit_price_ceiling: float = 0.85  # Binary market: exit at 85¢ (near resolution)
    
    # Expiry
    signal_ttl_hours: int = 24  # Signal expires after 24h
    
    # Processing
    batch_size: int = 50
    poll_interval_seconds: int = 30


class FreshWalletSignalConverter:
    """
    Converts fresh wallet alerts into actionable trading signals.
    
    The converter:
    1. Reads unprocessed alerts from fresh_wallet_alerts
    2. Applies filtering (min score, min size, etc.)
    3. Creates insider_trading_signals records
    4. Marks alerts as processed
    
    This enables the InsiderSignalStrategy to trade on fresh wallet activity
    detected by the real-time NewTraderDetector.
    """
    
    def __init__(
        self,
        session: Optional[AsyncSession] = None,
        config: Optional[ConversionConfig] = None,
        database: Optional[Any] = None,
    ):
        """
        Initialize the converter.

        Args:
            session: Database session (optional, prefer database)
            config: Conversion configuration
            database: Database object for session-per-operation (recommended)
        """
        self.session = session
        self._database = database
        self.config = config or ConversionConfig()
        self.logger = logger
        
        # Stats
        self.stats = {
            "alerts_processed": 0,
            "signals_created": 0,
            "alerts_filtered": 0,
            "errors": 0,
        }
        
        self._running = False
    
    async def convert_pending_alerts(self) -> int:
        """
        Convert all pending fresh wallet alerts to trading signals.
        
        Returns:
            Number of signals created
        """
        # Fetch unprocessed alerts above threshold
        alerts = await self._fetch_pending_alerts()
        
        if not alerts:
            return 0
        
        signals_created = 0
        
        for alert in alerts:
            try:
                if await self._should_convert(alert):
                    signal_id = await self._create_trading_signal(alert)
                    if signal_id:
                        await self._mark_alert_processed(alert["id"], signal_id)
                        signals_created += 1
                        self.stats["signals_created"] += 1
                else:
                    await self._mark_alert_filtered(alert["id"])
                    self.stats["alerts_filtered"] += 1
                
                self.stats["alerts_processed"] += 1
                
            except Exception as e:
                self.logger.error(
                    "convert_alert_failed",
                    alert_id=alert["id"],
                    error=str(e),
                )
                self.stats["errors"] += 1
        
        await self.session.commit()
        
        if signals_created > 0:
            self.logger.info(
                "alerts_converted_to_signals",
                alerts_processed=len(alerts),
                signals_created=signals_created,
            )
        
        return signals_created
    
    async def _fetch_pending_alerts(self) -> List[Dict]:
        """Fetch unprocessed high-suspicion alerts."""
        query = text("""
            SELECT
                id,
                trader_address,
                market_id,
                outcome_id,
                alert_type,
                trade_size_usd,
                trade_price,
                trade_side,
                wallet_age_hours,
                market_question,
                market_category,
                market_volume_24h,
                position_pct_of_liquidity,
                suspicion_score,
                confidence,
                contributing_factors,
                trade_timestamp,
                created_at
            FROM fresh_wallet_alerts
            WHERE processed = FALSE
              AND signal_generated = FALSE
              AND suspicion_score >= :min_score
              AND confidence >= :min_confidence
              AND trade_size_usd >= :min_trade_size
            ORDER BY suspicion_score DESC, trade_size_usd DESC
            LIMIT :batch_size
        """)
        
        result = await self.session.execute(query, {
            "min_score": self.config.min_suspicion_score,
            "min_confidence": self.config.min_confidence,
            "min_trade_size": float(self.config.min_trade_size_usd),
            "batch_size": self.config.batch_size,
        })
        
        rows = result.fetchall()
        
        return [
            {
                "id": row.id,
                "trader_address": row.trader_address,
                "market_id": row.market_id,
                "outcome_id": row.outcome_id,
                "alert_type": row.alert_type,
                "trade_size_usd": Decimal(str(row.trade_size_usd)) if row.trade_size_usd else Decimal("0"),
                "trade_price": float(row.trade_price) if row.trade_price else None,
                "trade_side": row.trade_side,
                "wallet_age_hours": float(row.wallet_age_hours) if row.wallet_age_hours else None,
                "market_question": row.market_question,
                "market_category": row.market_category,
                "market_volume_24h": Decimal(str(row.market_volume_24h)) if row.market_volume_24h else None,
                "position_pct_of_liquidity": float(row.position_pct_of_liquidity) if row.position_pct_of_liquidity else None,
                "suspicion_score": float(row.suspicion_score),
                "confidence": float(row.confidence),
                "contributing_factors": row.contributing_factors,
                "trade_timestamp": row.trade_timestamp,
                "created_at": row.created_at,
            }
            for row in rows
        ]
    
    async def _should_convert(self, alert: Dict) -> bool:
        """
        Determine if an alert should be converted to a signal.

        Additional filtering beyond the SQL query.
        Also resolves token_id → condition_id and attaches to alert dict.
        """
        # Skip if alert is too old
        if alert["created_at"]:
            # Use timezone-aware comparison
            now = datetime.now(timezone.utc)
            created_at = alert["created_at"]
            if created_at.tzinfo is None:
                # Make naive datetime timezone-aware
                created_at = created_at.replace(tzinfo=timezone.utc)
            age = now - created_at
            if age > timedelta(hours=self.config.signal_ttl_hours):
                return False

        # Skip if market_id is missing or invalid
        if not alert.get("market_id"):
            return False

        # Resolve token_id → condition_id early (used by dedup and signal creation)
        token_id = alert["market_id"]
        resolved_market_id = await self._resolve_market_id(token_id)
        if resolved_market_id:
            alert["_resolved_market_id"] = resolved_market_id
        else:
            alert["_resolved_market_id"] = token_id  # fallback

        # Check if we already have an active signal for this market
        # Use resolved condition_id for dedup (matches what we store in signals)
        existing = await self._check_existing_signal(
            alert["_resolved_market_id"],
            token_id,  # outcome_id = original token_id
        )
        if existing:
            return False

        return True
    
    async def _check_existing_signal(
        self,
        market_id: str,
        outcome_id: Optional[str],
    ) -> bool:
        """Check if there's already an active signal for this market."""
        if outcome_id:
            query = text("""
                SELECT 1 FROM insider_trading_signals
                WHERE market_id = :market_id
                  AND outcome_id = :outcome_id
                  AND status = 'active'
                  AND source_type = 'fresh_wallet'
                LIMIT 1
            """)
            result = await self.session.execute(query, {
                "market_id": market_id,
                "outcome_id": outcome_id,
            })
        else:
            query = text("""
                SELECT 1 FROM insider_trading_signals
                WHERE market_id = :market_id
                  AND status = 'active'
                  AND source_type = 'fresh_wallet'
                LIMIT 1
            """)
            result = await self.session.execute(query, {
                "market_id": market_id,
            })

        return result.fetchone() is not None
    
    async def _resolve_market_id(self, token_id: str) -> Optional[str]:
        """Resolve a token ID (outcome.id) to its market condition ID (markets.id).

        The subgraph provides raw CTF token IDs (77-char numbers), but downstream
        consumers (InsiderSignalStrategy, SignalCollector) look up by market
        condition ID (short numeric IDs like '1276976'). This resolution bridges
        the two ID spaces via the outcomes table.

        Returns:
            Market condition ID if found, None otherwise.
        """
        try:
            result = await self.session.execute(
                text("SELECT market_id FROM outcomes WHERE id = :token_id LIMIT 1"),
                {"token_id": token_id},
            )
            row = result.fetchone()
            return row.market_id if row else None
        except Exception as e:
            self.logger.debug("resolve_market_id_failed", token_id=token_id[:20], error=str(e))
            return None

    async def _create_trading_signal(self, alert: Dict) -> Optional[int]:
        """
        Create an insider_trading_signal from a fresh wallet alert.

        Returns:
            Signal ID if created, None otherwise
        """
        # Use pre-resolved market condition_id from _should_convert()
        token_id = alert["market_id"]
        resolved_market_id = alert.get("_resolved_market_id", token_id)

        # Use actual trade side if available (new alerts), fall back to BUY
        # Fresh wallets' first trade is almost always a buy (they have no existing positions)
        trade_side = alert.get("trade_side")
        if trade_side:
            direction = "BUY" if trade_side.upper() == "BUY" else "SELL"
        else:
            direction = "BUY"  # Safe default for legacy alerts without side
        
        # Calculate strength and confidence
        strength = alert["suspicion_score"]
        confidence = alert["confidence"]
        
        # Calculate expected edge
        # Higher suspicion = higher expected edge
        # But account for false positive probability
        false_positive_prob = 1.0 - confidence
        expected_edge = strength * (1 - false_positive_prob) * 0.15  # Max 15% edge
        
        # Position sizing based on score
        # Higher score = larger position (within limits)
        position_pct = min(
            self.config.max_position_pct,
            self.config.base_position_pct * (1 + (strength - 0.5) * self.config.position_scale_factor)
        )
        
        # Calculate position in USD (assuming $10k base capital for suggestion)
        base_capital = Decimal("10000")
        suggested_position_usd = base_capital * Decimal(str(position_pct))
        
        # Calculate max position based on market liquidity
        if alert.get("market_volume_24h"):
            # Don't take more than 5% of daily volume
            max_position_usd = min(
                suggested_position_usd * 2,
                alert["market_volume_24h"] * Decimal("0.05")
            )
        else:
            max_position_usd = suggested_position_usd * 2
        
        # Calculate entry/exit prices
        trade_price = alert.get("trade_price") or 0.5
        entry_price = trade_price
        if direction == "BUY":
            # Binary markets: use price ceiling (near resolution) instead of PnL %
            take_profit_price = min(0.95, max(self.config.take_profit_price_ceiling, entry_price * 2))
            stop_loss_price = max(0.05, entry_price * (1 - self.config.stop_loss_pct))
        else:
            # SELL: take profit is price going down toward 0
            take_profit_price = max(0.05, min(1.0 - self.config.take_profit_price_ceiling, entry_price * 0.5))
            stop_loss_price = min(0.95, entry_price * (1 + self.config.stop_loss_pct))
        
        # Calculate liquidity risk
        if alert.get("position_pct_of_liquidity"):
            liquidity_risk = min(1.0, alert["position_pct_of_liquidity"] * 5)  # Scale up
        else:
            liquidity_risk = 0.5  # Unknown = medium risk
        
        # Expiry
        expires_at = datetime.now(timezone.utc) + timedelta(hours=self.config.signal_ttl_hours)
        
        # Insert signal
        import json
        
        query = text("""
            INSERT INTO insider_trading_signals (
                source_type,
                source_id,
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
                factor_weights,
                false_positive_probability,
                liquidity_risk,
                suggested_position_pct,
                suggested_position_usd,
                max_position_usd,
                entry_price_target,
                take_profit_price,
                stop_loss_price,
                time_horizon_hours,
                status,
                expires_at,
                generated_at
            ) VALUES (
                'fresh_wallet',
                :source_id,
                :market_id,
                :outcome_id,
                :market_question,
                :direction,
                :strength,
                :confidence,
                :expected_edge,
                :fresh_wallet_score,
                NULL,
                NULL,
                NULL,
                NULL,
                :factor_weights,
                :false_positive_probability,
                :liquidity_risk,
                :suggested_position_pct,
                :suggested_position_usd,
                :max_position_usd,
                :entry_price_target,
                :take_profit_price,
                :stop_loss_price,
                :time_horizon_hours,
                'active',
                :expires_at,
                NOW()
            )
            RETURNING id
        """)
        
        result = await self.session.execute(query, {
            "source_id": alert["id"],
            "market_id": resolved_market_id,
            "outcome_id": token_id,  # Keep original token_id as outcome reference
            "market_question": alert.get("market_question"),
            "direction": direction,
            "strength": strength,
            "confidence": confidence,
            "expected_edge": expected_edge,
            "fresh_wallet_score": strength,  # Use suspicion score as fresh wallet score
            "factor_weights": json.dumps({
                "fresh_wallet": 1.0,  # 100% weight to fresh wallet for these signals
            }),
            "false_positive_probability": false_positive_prob,
            "liquidity_risk": liquidity_risk,
            "suggested_position_pct": position_pct,
            "suggested_position_usd": float(suggested_position_usd),
            "max_position_usd": float(max_position_usd),
            "entry_price_target": entry_price,
            "take_profit_price": take_profit_price,
            "stop_loss_price": stop_loss_price,
            "time_horizon_hours": self.config.default_time_horizon_hours,
            "expires_at": expires_at,
        })
        
        row = result.fetchone()
        return row[0] if row else None
    
    async def _mark_alert_processed(self, alert_id: int, signal_id: int) -> None:
        """Mark an alert as processed with signal generated."""
        query = text("""
            UPDATE fresh_wallet_alerts
            SET processed = TRUE,
                signal_generated = TRUE,
                signal_id = :signal_id
            WHERE id = :alert_id
        """)
        
        await self.session.execute(query, {
            "alert_id": alert_id,
            "signal_id": signal_id,
        })
    
    async def _mark_alert_filtered(self, alert_id: int) -> None:
        """Mark an alert as processed but filtered (no signal)."""
        query = text("""
            UPDATE fresh_wallet_alerts
            SET processed = TRUE,
                signal_generated = FALSE
            WHERE id = :alert_id
        """)
        
        await self.session.execute(query, {"alert_id": alert_id})
    
    async def run(self) -> None:
        """
        Run the converter continuously.

        Polls for new alerts and converts them to signals.
        Uses session-per-cycle when database is available to avoid
        connection poisoning from Railway proxy timeouts.
        """
        self._running = True
        self.logger.info(
            "fresh_wallet_signal_converter_started",
            min_score=self.config.min_suspicion_score,
            min_confidence=self.config.min_confidence,
            poll_interval=self.config.poll_interval_seconds,
        )

        while self._running:
            try:
                if self._database is not None:
                    # Session-per-cycle: fresh connection each poll
                    async with self._database.async_session() as session:
                        self.session = session
                        signals_created = await self.convert_pending_alerts()
                elif self.session is not None:
                    signals_created = await self.convert_pending_alerts()
                else:
                    self.logger.warning("converter_no_session_or_database")
                    signals_created = 0

                if signals_created > 0:
                    self.logger.debug(
                        "conversion_cycle_complete",
                        signals_created=signals_created,
                    )

            except Exception as e:
                self.logger.error("conversion_cycle_failed", error=str(e))
                self.stats["errors"] += 1

            await asyncio.sleep(self.config.poll_interval_seconds)
    
    def stop(self) -> None:
        """Stop the converter."""
        self._running = False
        self.logger.info("fresh_wallet_signal_converter_stopped")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get converter statistics."""
        return {
            **self.stats,
            "is_running": self._running,
            "config": {
                "min_suspicion_score": self.config.min_suspicion_score,
                "min_confidence": self.config.min_confidence,
                "min_trade_size_usd": float(self.config.min_trade_size_usd),
                "base_position_pct": self.config.base_position_pct,
                "max_position_pct": self.config.max_position_pct,
            },
        }


async def run_signal_converter(session: AsyncSession) -> None:
    """Convenience function to run the signal converter."""
    converter = FreshWalletSignalConverter(session)
    await converter.run()
