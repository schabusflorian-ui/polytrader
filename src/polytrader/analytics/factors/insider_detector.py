"""
Insider Detection System.

Detects traders with potential inside information by analyzing:
1. Unusually high win rates (>80%)
2. Early entry before major price moves (1-72 hours)
3. Category specialization with high accuracy (>85%)
4. Large positions before news/resolutions
5. Consistent timing patterns

This system flags suspicious patterns for review, not definitive proof of insider trading.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.category_thresholds import InsiderThresholds, get_thresholds
from polytrader.core.logging import get_logger
from polytrader.data.polymarket.data_client import DataClient

logger = get_logger(__name__)


@dataclass
class InsiderSignal:
    """A detected insider trading signal."""
    
    signal_type: str  # 'exceptional_win_rate', 'early_entry', 'category_specialist', 'prenews_positioning'
    value: float  # Signal strength (0-1)
    confidence: float  # Confidence in this signal (0-1)
    description: str
    evidence: Dict  # Supporting evidence


@dataclass
class InsiderScore:
    """Complete insider detection analysis for a trader."""
    
    trader_address: str
    insider_score: float  # Overall score (0-1), higher = more suspicious
    win_rate: float
    signals: List[InsiderSignal]
    confidence: float  # Overall confidence in the score
    flagged_for_review: bool
    timestamp: datetime


class InsiderDetector:
    """
    Service for detecting potential insider trading patterns.
    
    Uses multiple signals to identify traders who may have access to
    non-public information. Focuses on:
    - Exceptional performance (statistical anomalies)
    - Timing patterns (early entry before moves)
    - Category expertise (suspicious accuracy in specific areas)
    - Pre-news positioning (large bets before announcements)
    """
    
    # Thresholds for detection
    # UPDATED: Lowered from 0.80 to catch smart insiders who maintain 70-78% WR
    EXCEPTIONAL_WIN_RATE_THRESHOLD = 0.72  # >72% win rate is exceptional
    MODERATE_WIN_RATE_THRESHOLD = 0.68  # >68% combined with other signals
    HIGH_ACCURACY_THRESHOLD = 0.80  # >80% in category is suspicious (lowered from 85%)
    EARLY_ENTRY_MIN_HOURS = 1  # Minimum hours before move to count as early
    EARLY_ENTRY_MAX_HOURS = 72  # Maximum hours before move to count as early
    # UPDATED: Extended from 48h to 168h (7 days) for patient accumulators
    PRENEWS_WINDOW_HOURS = 168  # Hours before resolution to check for positioning
    PRENEWS_WINDOW_HOURS_SHORT = 48  # Short window for high-confidence signals
    # UPDATED: Lowered for graduated analysis (5-9 positions at reduced confidence)
    MIN_POSITIONS_FOR_ANALYSIS = 10  # Full analysis
    MIN_POSITIONS_GRADUATED = 5  # Graduated analysis at reduced confidence

    # UPDATED: Position thresholds lowered for micro-position detection
    LARGE_POSITION_THRESHOLD = 3000  # $3k+ is large (was $10k)
    MICRO_POSITION_THRESHOLD = 1000  # $1k+ for pattern detection
    VERY_LARGE_POSITION_THRESHOLD = 15000  # $15k+ is very large (was $25k)
    SELECTIVE_BETTING_MAX_POSITIONS = 20  # Few positions
    SELECTIVE_BETTING_MIN_WIN_RATE = 0.68  # But high win rate (lowered from 0.70)
    HIGH_CATEGORY_CONCENTRATION = 0.75  # 75%+ in one category (lowered from 80%)
    
    def __init__(
        self,
        session: AsyncSession,
        data_client: Optional[DataClient] = None
    ):
        """
        Initialize the insider detector.
        
        Args:
            session: Database session
            data_client: Polymarket Data API client
        """
        self.session = session
        self.data_client = data_client or DataClient()
        self.logger = logger
    
    async def analyze_trader_for_insider_signals(
        self,
        trader_address: str,
        market_category: Optional[str] = None
    ) -> Optional[InsiderScore]:
        """
        Analyze a trader for insider trading signals.

        Args:
            trader_address: Wallet address to analyze
            market_category: Optional market category for context-aware detection.
                           When provided, category accuracy is enriched using
                           the markets table instead of relying solely on API data.

        Returns:
            InsiderScore with detected signals, or None if insufficient data
        """
        try:
            # Resolve category-specific thresholds
            thresholds = get_thresholds(market_category)

            # Fetch trader positions from API
            positions = self.data_client.get_user_positions(
                user=trader_address,
                limit=500,
                sort_by="CASHPNL",
                sort_direction="DESC"
            )

            # Graduated analysis: full analysis for 10+, reduced confidence for 5-9
            position_count = len(positions) if positions else 0
            if position_count < self.MIN_POSITIONS_GRADUATED:
                self.logger.debug(
                    "insufficient_positions_for_analysis",
                    address=trader_address[:10],
                    positions=position_count
                )
                return None

            # Confidence modifier for graduated analysis
            confidence_modifier = 1.0 if position_count >= self.MIN_POSITIONS_FOR_ANALYSIS else 0.7
            
            # Calculate win rate
            win_rate = self._calculate_win_rate(positions)
            
            # Collect all signals
            signals: List[InsiderSignal] = []
            
            # Signal 1: Exceptional win rate (category-specific threshold)
            if win_rate > thresholds.exceptional_win_rate:
                signals.append(InsiderSignal(
                    signal_type='exceptional_win_rate',
                    value=win_rate,
                    confidence=0.7 * confidence_modifier,
                    description=f"Win rate of {win_rate:.1%} is exceptionally high",
                    evidence={
                        'win_rate': win_rate,
                        'profitable_positions': len([p for p in positions if p.get('cashPnl', 0) > 0]),
                        'total_positions': len(positions)
                    }
                ))
            # Signal 1b: Moderate win rate combined with other signals
            elif win_rate > thresholds.moderate_win_rate:
                signals.append(InsiderSignal(
                    signal_type='moderate_win_rate',
                    value=win_rate,
                    confidence=0.5 * confidence_modifier,  # Lower confidence, needs other signals
                    description=f"Win rate of {win_rate:.1%} is above average",
                    evidence={
                        'win_rate': win_rate,
                        'profitable_positions': len([p for p in positions if p.get('cashPnl', 0) > 0]),
                        'total_positions': len(positions)
                    }
                ))
            
            # Signal 2: Early entry timing
            early_entry_score = await self._analyze_entry_timing(positions)
            if early_entry_score > 0.5:  # >50% early entries is suspicious
                signals.append(InsiderSignal(
                    signal_type='early_entry',
                    value=early_entry_score,
                    confidence=0.8 * confidence_modifier,
                    description=f"Consistently enters {early_entry_score:.1%} of the time before major moves",
                    evidence={
                        'early_entry_rate': early_entry_score,
                        'positions_analyzed': len(positions)
                    }
                ))

            # Signal 3: Category specialization (category-specific threshold)
            category_accuracy = await self._analyze_category_accuracy(
                positions, trader_address=trader_address
            )
            for category, accuracy in category_accuracy.items():
                if accuracy > thresholds.high_category_accuracy:
                    # Skip 'Unknown' category - API often returns this
                    if category.lower() in ('unknown', 'other', ''):
                        continue
                    signals.append(InsiderSignal(
                        signal_type='category_specialist',
                        value=accuracy,
                        confidence=0.65 * confidence_modifier,
                        description=f"Unusually accurate in {category}: {accuracy:.1%}",
                        evidence={
                            'category': category,
                            'accuracy': accuracy,
                            'category_positions': self._count_category_positions(positions, category)
                        }
                    ))

            # Signal 4: Pre-news positioning (category-specific window)
            prenews_score = await self._analyze_prenews_positioning(trader_address, positions, thresholds)
            if prenews_score > 0.5:  # Lowered from 0.6 to catch more
                signals.append(InsiderSignal(
                    signal_type='prenews_positioning',
                    value=prenews_score,
                    confidence=0.85 * confidence_modifier,
                    description=f"Frequently takes large positions before resolutions: {prenews_score:.1%}",
                    evidence={
                        'prenews_positioning_rate': prenews_score
                    }
                ))

            # Signal 5: Large position sizes (category-specific thresholds)
            position_size_analysis = self._analyze_position_sizes(positions, thresholds)
            if position_size_analysis['large_position_ratio'] > 0.25:  # Lowered from 0.3
                signals.append(InsiderSignal(
                    signal_type='large_positions',
                    value=position_size_analysis['large_position_ratio'],
                    confidence=0.6 * confidence_modifier,
                    description=f"High proportion of large positions: {position_size_analysis['large_position_ratio']:.1%}",
                    evidence={
                        'large_position_ratio': position_size_analysis['large_position_ratio'],
                        'avg_position_size': position_size_analysis['avg_position_size'],
                        'max_position_size': position_size_analysis['max_position_size'],
                        'very_large_count': position_size_analysis['very_large_count']
                    }
                ))

            # Signal 6: Selective betting pattern
            # Few positions but high win rate = selective with information
            total_positions = len(positions)
            if (total_positions <= self.SELECTIVE_BETTING_MAX_POSITIONS
                    and win_rate >= self.SELECTIVE_BETTING_MIN_WIN_RATE):
                selectivity_score = win_rate * (1 - (total_positions / 50))  # Score increases with fewer positions
                signals.append(InsiderSignal(
                    signal_type='selective_betting',
                    value=selectivity_score,
                    confidence=0.7 * confidence_modifier,
                    description=f"Highly selective: {total_positions} positions with {win_rate:.1%} win rate",
                    evidence={
                        'total_positions': total_positions,
                        'win_rate': win_rate,
                        'selectivity_score': selectivity_score
                    }
                ))
            
            # Signal 7: Category concentration (NEW - from historical analysis)
            # Being highly concentrated in one category suggests specialized knowledge
            category_concentration = self._calculate_category_concentration(positions)
            if category_concentration['concentration'] >= self.HIGH_CATEGORY_CONCENTRATION:
                signals.append(InsiderSignal(
                    signal_type='category_concentration',
                    value=category_concentration['concentration'],
                    confidence=0.65 * confidence_modifier,
                    description=f"Highly concentrated in {category_concentration['primary_category']}: "
                               f"{category_concentration['concentration']:.1%}",
                    evidence={
                        'concentration': category_concentration['concentration'],
                        'primary_category': category_concentration['primary_category'],
                        'category_counts': category_concentration['category_counts']
                    }
                ))

            # Signal 8: Multi-wallet cluster membership (NEW - catches coordinated wallets)
            cluster_info = await self._check_wallet_cluster_membership(trader_address)
            if cluster_info and cluster_info.get('is_member'):
                # Wallet is part of a coordinated cluster
                cluster_score = cluster_info.get('insider_score', 0.5)
                signals.append(InsiderSignal(
                    signal_type='wallet_cluster',
                    value=cluster_score,
                    confidence=0.75 * confidence_modifier,
                    description=f"Part of coordinated wallet cluster (ID: {cluster_info.get('cluster_id')})",
                    evidence={
                        'cluster_id': cluster_info.get('cluster_id'),
                        'cluster_size': cluster_info.get('cluster_size'),
                        'is_insider_cluster': cluster_info.get('is_insider_cluster'),
                        'combined_win_rate': cluster_info.get('combined_win_rate'),
                    }
                ))

            # Signal 9: Micro-position accumulation pattern (category-specific thresholds)
            micro_pattern = self._analyze_micro_position_pattern(positions, thresholds)
            if micro_pattern['is_suspicious']:
                signals.append(InsiderSignal(
                    signal_type='micro_position_pattern',
                    value=micro_pattern['score'],
                    confidence=0.6 * confidence_modifier,
                    description=f"Accumulated {micro_pattern['micro_count']} micro-positions totaling ${micro_pattern['total_value']:,.0f}",
                    evidence={
                        'micro_count': micro_pattern['micro_count'],
                        'total_value': micro_pattern['total_value'],
                        'avg_position': micro_pattern['avg_position'],
                        'win_rate_micro': micro_pattern['win_rate'],
                    }
                ))

            # Calculate overall insider score
            insider_score = self._calculate_insider_score(signals)
            confidence = self._calculate_confidence(signals)
            flagged = insider_score > 0.7  # Flag if score >0.7
            
            result = InsiderScore(
                trader_address=trader_address,
                insider_score=insider_score,
                win_rate=win_rate,
                signals=signals,
                confidence=confidence,
                flagged_for_review=flagged,
                timestamp=datetime.now(timezone.utc)
            )
            
            # Save to database
            await self._save_insider_score(result)
            
            if flagged:
                self.logger.warning(
                    "insider_detected",
                    address=trader_address[:10],
                    score=insider_score,
                    signals=len(signals),
                    win_rate=win_rate
                )
            
            return result
            
        except Exception as e:
            self.logger.error(
                "insider_analysis_failed",
                address=trader_address[:10],
                error=str(e)
            )
            return None
    
    def _calculate_win_rate(self, positions: List[dict]) -> float:
        """Calculate win rate from positions.
        
        Args:
            positions: List of position dictionaries
            
        Returns:
            Win rate (0-1)
        """
        if not positions:
            return 0.0
        
        profitable = len([p for p in positions if p.get('cashPnl', 0) > 0])
        return profitable / len(positions)
    
    async def _analyze_entry_timing(self, positions: List[dict]) -> float:
        """
        Analyze if trader consistently enters early before major moves.
        
        For each profitable position:
        - Estimate entry time (from totalBought and avgPrice)
        - Find when major price move occurred (from OHLCV data)
        - Check if entry was 1-72 hours before the move
        
        Args:
            positions: List of position dictionaries
            
        Returns:
            Early entry score (0-1), higher = more consistent early entries
        """
        early_entries = 0
        analyzed = 0
        
        for position in positions:
            # Only analyze profitable positions
            if position.get('cashPnl', 0) <= 0:
                continue
            
            condition_id = position.get('conditionId')
            if not condition_id:
                continue
            
            try:
                # Get market price history to find major moves
                outcome_id = await self._get_outcome_id_from_condition(condition_id)
                if not outcome_id:
                    continue
                
                # Find when major price move occurred
                move_time = await self._find_major_price_move(outcome_id)
                if not move_time:
                    continue
                
                # Estimate entry time (approximate from current time - position age)
                # Note: Exact entry time not available from API, using approximation
                # This is a limitation - ideally would have trade history
                entry_time = await self._estimate_entry_time(position)
                if not entry_time:
                    continue
                
                # Calculate time delta
                time_delta_hours = (move_time - entry_time).total_seconds() / 3600
                
                # Check if within early entry window
                if self.EARLY_ENTRY_MIN_HOURS <= time_delta_hours <= self.EARLY_ENTRY_MAX_HOURS:
                    early_entries += 1
                
                analyzed += 1
                
            except Exception as e:
                self.logger.debug(
                    "timing_analysis_error",
                    condition_id=condition_id[:10] if condition_id else None,
                    error=str(e)
                )
                continue
        
        if analyzed == 0:
            return 0.0
        
        # Return ratio of early entries
        return early_entries / analyzed
    
    async def _analyze_category_accuracy(
        self,
        positions: List[dict],
        trader_address: Optional[str] = None,
    ) -> Dict[str, float]:
        """
        Analyze trader accuracy in specific categories.

        Political insiders might be highly accurate in politics markets,
        sports insiders in sports markets, etc.

        Uses two sources for category data:
        1. Position API data (position.get('category')) — often 'Unknown'
        2. Markets table lookup (fallback for Unknown categories)

        When trader_address is provided, persists results to trader_category_accuracy
        table for future baseline analysis.

        Args:
            positions: List of position dictionaries
            trader_address: Optional wallet address for persisting accuracy data

        Returns:
            Dictionary mapping category to accuracy (0-1)
        """
        category_stats: Dict[str, Dict[str, int]] = {}

        # Collect market IDs with Unknown categories for batch lookup
        unknown_market_ids = []
        for position in positions:
            category = position.get('category', 'Unknown')
            if category.lower() in ('unknown', 'other', ''):
                market_slug = position.get('slug', '')
                market_id = position.get('market', {}).get('id', '') or position.get('market_id', '')
                if market_id:
                    unknown_market_ids.append((market_id, position))

        # Batch lookup categories from markets table for positions with Unknown category
        market_id_to_category: Dict[str, str] = {}
        if unknown_market_ids:
            ids_to_lookup = [mid for mid, _ in unknown_market_ids]
            try:
                query = text("""
                    SELECT id, category FROM markets
                    WHERE id = ANY(:market_ids) AND category IS NOT NULL
                """)
                result = await self.session.execute(query, {"market_ids": ids_to_lookup})
                for row in result.fetchall():
                    if row.category:
                        market_id_to_category[row.id] = row.category
            except Exception as e:
                self.logger.debug("category_lookup_failed", error=str(e))

        # Build per-category stats
        for position in positions:
            category = position.get('category', 'Unknown')

            # Fallback to markets table if API returned Unknown
            if category.lower() in ('unknown', 'other', ''):
                market_id = position.get('market', {}).get('id', '') or position.get('market_id', '')
                category = market_id_to_category.get(market_id, 'Unknown')

            if category.lower() in ('unknown', 'other', ''):
                continue  # Skip truly unknown categories

            if category not in category_stats:
                category_stats[category] = {'correct': 0, 'total': 0}

            category_stats[category]['total'] += 1

            # Count as correct if profitable
            if position.get('cashPnl', 0) > 0:
                category_stats[category]['correct'] += 1

        # Calculate accuracy per category
        accuracies = {}
        for category, stats in category_stats.items():
            if stats['total'] >= 5:  # Minimum sample size
                accuracies[category] = stats['correct'] / stats['total']

        # Persist to trader_category_accuracy table if we have a trader address
        if trader_address and category_stats:
            await self._persist_category_accuracy(trader_address, category_stats)

        return accuracies

    async def _persist_category_accuracy(
        self,
        trader_address: str,
        category_stats: Dict[str, Dict[str, int]],
    ) -> None:
        """
        Persist per-category accuracy to trader_category_accuracy table.

        Uses UPSERT (ON CONFLICT UPDATE) to keep data current.

        Args:
            trader_address: Wallet address
            category_stats: Per-category correct/total counts
        """
        upsert_query = text("""
            INSERT INTO trader_category_accuracy (
                trader_id, category, total_positions, profitable_positions,
                accuracy, last_updated
            ) VALUES (
                :trader_id, :category, :total, :profitable,
                :accuracy, NOW()
            )
            ON CONFLICT (trader_id, category)
            DO UPDATE SET
                total_positions = EXCLUDED.total_positions,
                profitable_positions = EXCLUDED.profitable_positions,
                accuracy = EXCLUDED.accuracy,
                last_updated = NOW()
        """)

        for category, stats in category_stats.items():
            if stats['total'] < 3:  # Don't persist tiny samples
                continue
            accuracy = stats['correct'] / stats['total'] if stats['total'] > 0 else 0.0
            try:
                await self.session.execute(upsert_query, {
                    "trader_id": trader_address,
                    "category": category,
                    "total": stats['total'],
                    "profitable": stats['correct'],
                    "accuracy": accuracy,
                })
            except Exception as e:
                # Non-critical — FK constraint may fail if trader not in trader_profiles
                self.logger.debug(
                    "category_accuracy_persist_failed",
                    trader=trader_address[:10],
                    category=category,
                    error=str(e),
                )
        try:
            await self.session.commit()
        except Exception:
            await self.session.rollback()
    
    def _count_category_positions(self, positions: List[dict], category: str) -> int:
        """Count positions in a specific category."""
        return len([p for p in positions if p.get('category') == category])
    
    async def _analyze_prenews_positioning(
        self,
        trader_address: str,
        positions: List[dict],
        thresholds: Optional[InsiderThresholds] = None,
    ) -> float:
        """
        Detect if trader takes large positions just before news/resolutions.

        Checks for pattern of:
        - Large position increases within the category prenews window before resolution
        - Consistent timing across multiple markets

        Args:
            trader_address: Wallet address
            positions: Current positions
            thresholds: Category-specific thresholds (uses defaults if None)

        Returns:
            Pre-news positioning score (0-1)
        """
        t = thresholds or get_thresholds()

        # Check if we have snapshot data
        snapshot_count_query = text("""
            SELECT COUNT(*) FROM (
                SELECT 1 FROM whale_position_snapshots
                WHERE whale_address = :address
                GROUP BY whale_address, snapshot_timestamp
            ) t
        """)

        try:
            result = await self.session.execute(snapshot_count_query, {"address": trader_address})
            snapshot_count = result.scalar()

            if snapshot_count and snapshot_count > 0:
                # Use historical snapshots for accurate timing analysis
                return await self._analyze_prenews_from_snapshots(trader_address, t)
            else:
                # Fallback: Analyze current positions
                return self._estimate_prenews_from_positions(positions, t)

        except Exception as e:
            self.logger.debug("prenews_analysis_error", error=str(e))
            # Fallback on error
            return self._estimate_prenews_from_positions(positions, t)
    
    async def _analyze_prenews_from_snapshots(
        self,
        trader_address: str,
        thresholds: Optional[InsiderThresholds] = None,
    ) -> float:
        """Analyze pre-news positioning using historical snapshots (normalized schema)."""
        t = thresholds or get_thresholds()

        # Use category-specific prenews window and position size floor.
        # Multiply integer hours by 1-hour interval to avoid string injection.
        query = text("""
            WITH agg AS (
                SELECT
                    whale_address,
                    snapshot_timestamp,
                    SUM(position_value_usd) AS total_value,
                    COUNT(*) AS position_count
                FROM whale_position_snapshots
                WHERE whale_address = :trader_address
                GROUP BY whale_address, snapshot_timestamp
                HAVING COUNT(*) > 0
            )
            SELECT
                COUNT(*) AS total_snapshots,
                COUNT(CASE
                    WHEN m.end_date IS NOT NULL
                    AND agg.snapshot_timestamp > (m.end_date - (:prenews_hours * INTERVAL '1 hour'))
                    AND agg.snapshot_timestamp < m.end_date
                    AND agg.total_value > :min_position_value
                    THEN 1
                END) AS prenews_positions
            FROM agg
            LEFT JOIN LATERAL (
                SELECT DISTINCT m.end_date
                FROM markets m
                WHERE m.end_date > agg.snapshot_timestamp - INTERVAL '60 days'
                  AND m.end_date < agg.snapshot_timestamp + INTERVAL '60 days'
                LIMIT 1
            ) m ON TRUE
        """)

        try:
            result = await self.session.execute(query, {
                "trader_address": trader_address,
                "prenews_hours": t.prenews_window_hours,
                "min_position_value": t.large_position_usd,
            })
            row = result.fetchone()

            if not row or row.total_snapshots == 0:
                return 0.0

            prenews_ratio = row.prenews_positions / row.total_snapshots
            return float(prenews_ratio)

        except Exception as e:
            self.logger.debug("snapshot_prenews_analysis_error", error=str(e))
            return 0.0
    
    def _estimate_prenews_from_positions(
        self,
        positions: List[dict],
        thresholds: Optional[InsiderThresholds] = None,
    ) -> float:
        """Estimate pre-news positioning from current positions (fallback).

        Looks for large positions in markets that are close to resolution.
        Uses category-specific position size thresholds.
        """
        t = thresholds or get_thresholds()
        if not positions:
            return 0.0

        prenews_count = 0
        total_significant = 0

        for pos in positions:
            position_value = pos.get('currentValue', 0)

            # Only consider significant positions (category-specific floor)
            if position_value < t.large_position_usd:
                continue

            total_significant += 1

            # Proxy for "recent entry": high current value vs cost
            # Combined with very_large size = suspicious pre-news positioning
            total_bought = pos.get('totalBought', 1)
            value_ratio = position_value / total_bought if total_bought > 0 else 1.0

            if value_ratio > 0.9 and position_value > t.very_large_position_usd:
                prenews_count += 1
        
        if total_significant == 0:
            return 0.0
        
        return prenews_count / total_significant
    
    def _calculate_insider_score(self, signals: List[InsiderSignal]) -> float:
        """
        Calculate overall insider score from individual signals.
        
        Uses weighted average of signal values weighted by confidence.
        
        Args:
            signals: List of detected signals
            
        Returns:
            Overall insider score (0-1)
        """
        if not signals:
            return 0.0
        
        # Weight each signal by its confidence
        weighted_sum = sum(signal.value * signal.confidence for signal in signals)
        total_weight = sum(signal.confidence for signal in signals)
        
        if total_weight == 0:
            return 0.0
        
        # Normalize to 0-1 range
        score = weighted_sum / total_weight
        
        # Apply non-linear scaling - multiple signals increase score more
        if len(signals) >= 3:
            score = min(score * 1.2, 1.0)  # Boost if multiple signals
        
        return score
    
    def _calculate_confidence(self, signals: List[InsiderSignal]) -> float:
        """
        Calculate confidence in the overall insider score.
        
        Higher confidence with:
        - More signals detected
        - Higher individual signal confidences
        - More diverse signal types
        
        Args:
            signals: List of detected signals
            
        Returns:
            Overall confidence (0-1)
        """
        if not signals:
            return 0.0
        
        # Base confidence on average signal confidence
        avg_confidence = sum(s.confidence for s in signals) / len(signals)
        
        # Boost for multiple signals
        signal_count_factor = min(len(signals) / 4, 1.0)  # Max at 4 signals
        
        # Boost for diverse signal types
        unique_types = len(set(s.signal_type for s in signals))
        diversity_factor = min(unique_types / 3, 1.0)  # Max at 3 types
        
        # Weighted combination
        confidence = (
            avg_confidence * 0.5 +
            signal_count_factor * 0.3 +
            diversity_factor * 0.2
        )
        
        return confidence
    
    async def _save_insider_score(self, score: InsiderScore) -> None:
        """Save insider score to database.
        
        Args:
            score: InsiderScore to save
        """
        try:
            # Convert signals to JSON
            signals_json = [
                {
                    'type': s.signal_type,
                    'value': float(s.value),
                    'confidence': float(s.confidence),
                    'description': s.description,
                    'evidence': s.evidence
                }
                for s in score.signals
            ]
            
            query = text("""
                INSERT INTO insider_scores (
                    trader_id,
                    insider_score,
                    win_rate,
                    early_entry_score,
                    category_specialist_score,
                    prenews_positioning_score,
                    confidence,
                    signals,
                    flagged_for_review
                ) VALUES (
                    :trader_id,
                    :insider_score,
                    :win_rate,
                    :early_entry_score,
                    :category_specialist_score,
                    :prenews_positioning_score,
                    :confidence,
                    CAST(:signals AS jsonb),
                    :flagged_for_review
                )
            """)
            
            # Extract component scores from signals
            early_entry_score = next(
                (s.value for s in score.signals if s.signal_type == 'early_entry'),
                None
            )
            category_specialist_score = max(
                [s.value for s in score.signals if s.signal_type == 'category_specialist'],
                default=None
            )
            prenews_score = next(
                (s.value for s in score.signals if s.signal_type == 'prenews_positioning'),
                None
            )
            
            await self.session.execute(query, {
                "trader_id": score.trader_address,
                "insider_score": float(score.insider_score),
                "win_rate": float(score.win_rate),
                "early_entry_score": float(early_entry_score) if early_entry_score else None,
                "category_specialist_score": float(category_specialist_score) if category_specialist_score else None,
                "prenews_positioning_score": float(prenews_score) if prenews_score else None,
                "confidence": float(score.confidence),
                "signals": str(signals_json).replace("'", '"'),  # Convert to JSON string
                "flagged_for_review": score.flagged_for_review
            })
            
            await self.session.commit()
            
            self.logger.info(
                "insider_score_saved",
                address=score.trader_address[:10],
                score=score.insider_score,
                flagged=score.flagged_for_review
            )
            
        except Exception as e:
            self.logger.error(
                "save_insider_score_failed",
                address=score.trader_address[:10],
                error=str(e)
            )
            await self.session.rollback()
    
    async def generate_insider_alerts(self) -> List[Dict]:
        """
        Generate alerts for traders with high insider scores.
        
        Checks insider_scores table for:
        - Insider score > 0.8
        - Win rate > 85%
        - Not yet flagged for review
        
        Returns:
            List of alert dictionaries
        """
        query = text("""
            SELECT 
                ins.trader_id,
                ins.insider_score,
                ins.win_rate,
                ins.signals,
                ins.confidence,
                tp.total_pnl,
                tp.total_trades,
                tp.trader_tier
            FROM insider_scores ins
            JOIN trader_profiles tp ON ins.trader_id = tp.trader_id
            WHERE ins.insider_score > 0.8
              AND ins.flagged_for_review = FALSE
              AND ins.calculated_date = CURRENT_DATE
            ORDER BY ins.insider_score DESC, ins.confidence DESC
        """)
        
        result = await self.session.execute(query)
        rows = result.fetchall()
        
        alerts = []
        for row in rows:
            # Create insider alert
            await self._create_insider_alert(
                trader_id=row.trader_id,
                alert_type='high_score',
                description=f"Insider score of {row.insider_score:.2f} (confidence: {row.confidence:.2f})",
                score=row.insider_score,
                evidence={
                    'insider_score': float(row.insider_score),
                    'win_rate': float(row.win_rate),
                    'confidence': float(row.confidence),
                    'total_pnl': float(row.total_pnl),
                    'total_trades': row.total_trades,
                    'signals': row.signals
                }
            )
            
            alerts.append({
                'trader_id': row.trader_id,
                'insider_score': float(row.insider_score),
                'win_rate': float(row.win_rate),
                'confidence': float(row.confidence)
            })
        
        self.logger.info(
            "insider_alerts_generated",
            count=len(alerts)
        )
        
        return alerts
    
    async def _create_insider_alert(
        self,
        trader_id: str,
        alert_type: str,
        description: str,
        score: float,
        evidence: Dict,
        market_id: Optional[str] = None,
        market_title: Optional[str] = None
    ) -> None:
        """Create an insider alert in the database.
        
        Args:
            trader_id: Wallet address
            alert_type: Type of alert
            description: Alert description
            score: Insider score
            evidence: Supporting evidence
            market_id: Optional market ID
            market_title: Optional market title
        """
        try:
            query = text("""
                INSERT INTO insider_alerts (
                    trader_id,
                    alert_type,
                    market_id,
                    market_title,
                    description,
                    score,
                    evidence
                ) VALUES (
                    :trader_id,
                    :alert_type,
                    :market_id,
                    :market_title,
                    :description,
                    :score,
                    CAST(:evidence AS jsonb)
                )
            """)
            
            await self.session.execute(query, {
                "trader_id": trader_id,
                "alert_type": alert_type,
                "market_id": market_id,
                "market_title": market_title,
                "description": description,
                "score": float(score),
                "evidence": str(evidence).replace("'", '"')
            })
            
            await self.session.commit()
            
        except Exception as e:
            self.logger.error(
                "create_insider_alert_failed",
                trader_id=trader_id[:10],
                error=str(e)
            )
            await self.session.rollback()
    
    # Helper methods for NEW signals from historical analysis
    
    def _analyze_position_sizes(
        self, positions: List[dict], thresholds: Optional[InsiderThresholds] = None
    ) -> Dict:
        """
        Analyze position sizes for insider patterns.

        Insiders often take large positions when they have information.

        Args:
            positions: List of position dictionaries
            thresholds: Category-specific thresholds (uses defaults if None)

        Returns:
            Dict with position size metrics
        """
        t = thresholds or get_thresholds()
        if not positions:
            return {
                'large_position_ratio': 0.0,
                'avg_position_size': 0.0,
                'max_position_size': 0.0,
                'very_large_count': 0
            }

        position_sizes = []
        large_count = 0
        very_large_count = 0

        for pos in positions:
            # Use currentValue or totalBought as position size
            size = float(pos.get('currentValue', 0) or pos.get('totalBought', 0) or 0)
            position_sizes.append(size)

            if size >= t.large_position_usd:
                large_count += 1
            if size >= t.very_large_position_usd:
                very_large_count += 1
        
        return {
            'large_position_ratio': large_count / len(positions) if positions else 0.0,
            'avg_position_size': sum(position_sizes) / len(position_sizes) if position_sizes else 0.0,
            'max_position_size': max(position_sizes) if position_sizes else 0.0,
            'very_large_count': very_large_count
        }
    
    def _calculate_category_concentration(self, positions: List[dict]) -> Dict:
        """
        Calculate how concentrated bets are in specific categories.
        
        Insiders often specialize in one area where they have information.
        
        Args:
            positions: List of position dictionaries
            
        Returns:
            Dict with category concentration metrics
        """
        from collections import defaultdict
        
        category_counts = defaultdict(int)
        
        for pos in positions:
            # Try to get category from market info in position
            market = pos.get('market', {})
            if isinstance(market, dict):
                category = market.get('category', 'unknown')
            else:
                category = 'unknown'
            
            category_counts[category] += 1
        
        total_positions = sum(category_counts.values())
        if total_positions == 0:
            return {
                'concentration': 0.0,
                'primary_category': None,
                'category_counts': {}
            }
        
        # Find primary category
        primary_category = max(category_counts, key=category_counts.get)
        max_count = category_counts[primary_category]
        
        # Calculate concentration
        concentration = max_count / total_positions
        
        return {
            'concentration': concentration,
            'primary_category': primary_category,
            'category_counts': dict(category_counts)
        }
    
    async def _get_category_from_market(self, condition_id: str) -> Optional[str]:
        """
        Get the category for a market from the database.
        
        This provides more accurate category info than the API response.
        
        Args:
            condition_id: The condition ID (clob_token_id)
            
        Returns:
            Category string or None
        """
        try:
            query = text("""
                SELECT m.category
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE o.clob_token_id = :condition_id
                LIMIT 1
            """)
            result = await self.session.execute(query, {"condition_id": condition_id})
            row = result.fetchone()
            return row.category if row else None
        except Exception as e:
            self.logger.debug("category_lookup_failed", error=str(e))
            return None
    
    # Helper methods for timing analysis
    
    async def _get_outcome_id_from_condition(self, condition_id: str) -> Optional[str]:
        """Get outcome_id from condition_id."""
        query = text("""
            SELECT id FROM outcomes WHERE clob_token_id = :condition_id LIMIT 1
        """)
        result = await self.session.execute(query, {"condition_id": condition_id})
        row = result.fetchone()
        return row.id if row else None
    
    async def _find_major_price_move(self, outcome_id: str) -> Optional[datetime]:
        """Find when a major price move occurred for an outcome."""
        query = text("""
            SELECT timestamp
            FROM ohlcv_bars
            WHERE outcome_id = :outcome_id
              AND ABS(close - open) > 0.1  -- >10% move
            ORDER BY ABS(close - open) DESC
            LIMIT 1
        """)
        result = await self.session.execute(query, {"outcome_id": outcome_id})
        row = result.fetchone()
        return row.timestamp if row else None
    
    async def _estimate_entry_time(self, position: dict) -> Optional[datetime]:
        """Estimate entry time for a position.
        
        Note: Exact entry time not available from API.
        Uses whale_position_snapshots if available, otherwise approximates.
        """
        condition_id = position.get('conditionId')
        if not condition_id:
            return None
        
        # Try to get from whale position snapshots (normalized: outcome_id = conditionId)
        try:
            query = text("""
                SELECT MIN(snapshot_timestamp) AS first_seen
                FROM whale_position_snapshots
                WHERE outcome_id = :condition_id
                LIMIT 1
            """)
            result = await self.session.execute(query, {"condition_id": condition_id})
            row = result.fetchone()
            if row and row.first_seen:
                return row.first_seen
        except Exception as e:
            self.logger.debug("snapshot_lookup_failed", error=str(e))
        
        # Fallback 1: Use market creation date as upper bound
        try:
            outcome_id = await self._get_outcome_id_from_condition(condition_id)
            if outcome_id:
                query = text("""
                    SELECT m.created_at
                    FROM markets m
                    JOIN outcomes o ON o.market_id = m.id
                    WHERE o.id = :outcome_id
                    LIMIT 1
                """)
                result = await self.session.execute(query, {"outcome_id": outcome_id})
                row = result.fetchone()
                if row and row.created_at:
                    # Estimate entry as 25% through market lifetime
                    return row.created_at + timedelta(days=2)
        except Exception as e:
            self.logger.debug("market_date_lookup_failed", error=str(e))
        
        # Fallback 2: Approximate from position value/cost
        # Large positions relative to total bought suggest recent activity
        current_value = position.get('currentValue', 0)
        total_bought = position.get('totalBought', 0)
        
        if total_bought > 0:
            # If currentValue ≈ totalBought, position is recent
            value_ratio = current_value / total_bought if total_bought > 0 else 1.0
            if value_ratio > 0.9:
                # Recent position (within 3 days)
                return datetime.now(timezone.utc) - timedelta(days=3)
            elif value_ratio > 0.7:
                # Moderate age (within 7 days)
                return datetime.now(timezone.utc) - timedelta(days=7)
            else:
                # Older position (within 14 days)
                return datetime.now(timezone.utc) - timedelta(days=14)
        
        # Final fallback: assume moderate age
        return datetime.now(timezone.utc) - timedelta(days=7)

    async def _check_wallet_cluster_membership(
        self,
        trader_address: str
    ) -> Optional[Dict]:
        """
        Check if trader is part of a coordinated wallet cluster.

        Multi-wallet insiders often split activity across multiple wallets.
        This method cross-references with the wallet_clusters table to detect
        if this trader is part of a known coordinated group.

        Args:
            trader_address: Wallet address to check

        Returns:
            Dict with cluster info if member, None otherwise
        """
        try:
            query = text("""
                SELECT
                    wc.id AS cluster_id,
                    wc.cluster_type,
                    wc.is_insider_cluster,
                    wc.insider_score,
                    wc.combined_win_rate,
                    wc.combined_pnl,
                    (
                        SELECT COUNT(*)
                        FROM cluster_memberships cm2
                        WHERE cm2.cluster_id = wc.id
                    ) AS cluster_size,
                    cm.confidence AS membership_confidence
                FROM cluster_memberships cm
                JOIN wallet_clusters wc ON cm.cluster_id = wc.id
                WHERE cm.trader_address = :trader_address
                  AND wc.is_active = TRUE
                ORDER BY wc.insider_score DESC
                LIMIT 1
            """)

            result = await self.session.execute(query, {"trader_address": trader_address})
            row = result.fetchone()

            if not row:
                return None

            return {
                'is_member': True,
                'cluster_id': row.cluster_id,
                'cluster_type': row.cluster_type,
                'is_insider_cluster': row.is_insider_cluster,
                'insider_score': float(row.insider_score) if row.insider_score else 0.5,
                'combined_win_rate': float(row.combined_win_rate) if row.combined_win_rate else None,
                'combined_pnl': float(row.combined_pnl) if row.combined_pnl else None,
                'cluster_size': row.cluster_size,
                'membership_confidence': float(row.membership_confidence) if row.membership_confidence else 0.5,
            }

        except Exception as e:
            self.logger.debug("cluster_membership_check_failed", error=str(e))
            return None

    def _analyze_micro_position_pattern(
        self,
        positions: List[dict],
        thresholds: Optional[InsiderThresholds] = None,
    ) -> Dict:
        """
        Analyze for micro-position accumulation pattern.

        Sophisticated insiders often make many small trades ($1k-$3k each)
        that sum to large exposure, avoiding single large-trade detection.

        Args:
            positions: List of position dictionaries
            thresholds: Category-specific thresholds (uses defaults if None)

        Returns:
            Dict with pattern analysis results
        """
        t = thresholds or get_thresholds()
        if not positions:
            return {
                'is_suspicious': False,
                'score': 0.0,
                'micro_count': 0,
                'total_value': 0.0,
                'avg_position': 0.0,
                'win_rate': 0.0,
            }

        # Identify micro-positions (between micro and large thresholds)
        micro_positions = []
        for pos in positions:
            size = float(pos.get('currentValue', 0) or pos.get('totalBought', 0) or 0)
            if t.micro_position_usd <= size < t.large_position_usd:
                micro_positions.append({
                    'size': size,
                    'profitable': pos.get('cashPnl', 0) > 0
                })

        if not micro_positions:
            return {
                'is_suspicious': False,
                'score': 0.0,
                'micro_count': 0,
                'total_value': 0.0,
                'avg_position': 0.0,
                'win_rate': 0.0,
            }

        micro_count = len(micro_positions)
        total_value = sum(p['size'] for p in micro_positions)
        avg_position = total_value / micro_count if micro_count > 0 else 0
        micro_wins = sum(1 for p in micro_positions if p['profitable'])
        win_rate = micro_wins / micro_count if micro_count > 0 else 0

        # Pattern is suspicious if:
        # - Many micro-positions (10+)
        # - Total value exceeds $20k
        # - Win rate is high (>65%)
        is_suspicious = (
            micro_count >= 10 and
            total_value >= 20000 and
            win_rate >= 0.65
        )

        # Score based on how much the pattern matches insider behavior
        score = 0.0
        if micro_count >= 10:
            score += 0.3 * min(micro_count / 30, 1.0)  # More micro-positions = higher score
        if total_value >= 20000:
            score += 0.3 * min(total_value / 100000, 1.0)  # Higher total = higher score
        if win_rate >= 0.65:
            score += 0.4 * min((win_rate - 0.5) / 0.3, 1.0)  # Higher WR = higher score

        return {
            'is_suspicious': is_suspicious,
            'score': score,
            'micro_count': micro_count,
            'total_value': total_value,
            'avg_position': avg_position,
            'win_rate': win_rate,
        }
