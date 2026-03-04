"""
Main Kelly bet sizing engine.

Integrates all components to provide comprehensive Kelly-based bet sizing
with portfolio optimization.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.exceptions import BetSizingError, ValidationError
from polytrader.core.logging import get_logger
from polytrader.core.models import Position
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide
from polytrader.risk.polymarket.bet_sizing_interface import (
    BetSizingEngine,
    BetSizingRequest,
    BetSizingResult,
)
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.constraint_enforcer import ConstraintEnforcer
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.fractional_scaler import FractionalKellyScaler
from polytrader.risk.polymarket.kelly.bankroll_manager import (
    BankrollManager,
    BankrollMetrics,
)
from polytrader.risk.polymarket.kelly.clv_tracker import CLVTracker
from polytrader.risk.polymarket.kelly.kelly_metrics import KellyMetrics, MetricsCollector
from polytrader.risk.polymarket.kelly.liquidity_analyzer import LiquidityAnalyzer
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.kelly.orderbook_aware_sizer import OrderbookAwareSizer
from polytrader.signals.polymarket.regime_detector import RegimeDetector
from polytrader.risk.polymarket.kelly.robust_kelly import RobustKellyCalculator
from polytrader.risk.polymarket.kelly.tail_risk_manager import TailRiskManager
from polytrader.risk.polymarket.kelly.portfolio_optimizer import PortfolioKellyOptimizer
from polytrader.risk.polymarket.kelly.probability_calibrator import (
    ProbabilityCalibrator,
)
from polytrader.risk.polymarket.kelly.rebalancer import Rebalancer
from polytrader.risk.polymarket.kelly.portfolio_variance import PortfolioVarianceCalculator
from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
from polytrader.risk.polymarket.liquidity_tiers import (
    LiquidityTierClassifier,
    LiquidityTierConfig,
)
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker

logger = get_logger(__name__)

# Strategy names that are "tail risk optionality" (Universa-style); subject to tail caps (B1/B2).
_TAIL_STRATEGY_NAMES = frozenset({"tail_risk_optionality", "tail_risk_optionality_conservative"})


class KellyBetSizingEngine(BetSizingEngine):
    """Kelly bet sizing engine with portfolio optimization.
    
    Implements the BetSizingEngine interface and provides comprehensive
    Kelly-based position sizing with:
    - Probability calibration
    - Portfolio optimization
    - Correlation handling
    - Fractional Kelly with adaptive scaling
    - Constraint enforcement
    - Rebalancing
    """

    def __init__(
        self,
        config: KellyConfig,
        risk_manager: PolymarketRiskManager,
        performance_tracker: Optional[StrategyPerformanceTracker] = None,
        database = None,
        correlation_monitor: Optional["CorrelationMonitorService"] = None,
    ):
        """Initialize Kelly bet sizing engine.

        Args:
            config: Kelly configuration.
            risk_manager: Risk manager for constraint validation.
            performance_tracker: Optional strategy performance tracker for calibration.
            database: Optional database instance for price-based correlation.
            correlation_monitor: Optional pre-computed correlation cache from background service.
        """
        self.config = config
        self.risk_manager = risk_manager
        self.performance_tracker = performance_tracker
        self.database = database
        self.correlation_monitor = correlation_monitor
        
        # Initialize components
        self.probability_calibrator = ProbabilityCalibrator(
            config, performance_tracker
        )
        self.correlation_estimator = CorrelationEstimator(config, database=database)
        self.portfolio_optimizer = PortfolioKellyOptimizer(config)
        self.portfolio_variance_calculator = PortfolioVarianceCalculator(config)
        self.systemic_risk_analyzer = SystemicRiskAnalyzer(
            correlation_threshold=getattr(config, 'systemic_risk_correlation_threshold', 0.5),
            importance_threshold=getattr(config, 'systemic_risk_importance_threshold', 0.15),
            contagion_threshold=getattr(config, 'systemic_risk_contagion_threshold', 0.5),
        )
        self.fractional_scaler = FractionalKellyScaler(config)
        self.constraint_enforcer = ConstraintEnforcer(config, risk_manager)
        self.rebalancer = Rebalancer(config)
        self.liquidity_analyzer = LiquidityAnalyzer(config)
        self.robust_kelly = RobustKellyCalculator(config)
        self.tail_risk_manager = TailRiskManager(config)
        self.orderbook_aware_sizer = OrderbookAwareSizer(config)
        self.clv_tracker = CLVTracker(config)
        self.regime_detector = RegimeDetector(config)
        self.bankroll_manager = BankrollManager(config)
        self.metrics_collector = MetricsCollector()
        
        # Initialize liquidity tier classifier
        self.liquidity_classifier = LiquidityTierClassifier(LiquidityTierConfig())
        
        # Initialize edge estimation integration
        from polytrader.risk.polymarket.edge_integration import EdgeEstimationIntegration
        from polytrader.risk.polymarket.volatility_calculator import VolatilityCalculator
        from polytrader.signals.polymarket.bot_activity_detector import BotActivityDetector
        
        self.edge_integration = EdgeEstimationIntegration(
            performance_tracker=performance_tracker
        )
        self._use_enhanced_edge = getattr(config, 'use_enhanced_edge', True)
        
        # Initialize volatility and bot activity detectors
        self.volatility_calc = VolatilityCalculator(database=database)
        self.bot_detector = BotActivityDetector()
        
        # Track active bets
        self._active_bets: dict[str, ActiveBet] = {}
        self._markets: dict[str, Market] = {}
        self._peak_equity: Optional[Decimal] = None
        
        # Performance optimization: caching
        self._correlation_cache: Optional[CorrelationMatrix] = None
        self._correlation_cache_time: Optional[datetime] = None
        self._calibration_cache: dict[str, tuple[float, float, datetime]] = {}
        """Cache of (probability, uncertainty, timestamp) per strategy."""
        
        # Track return history for dynamic correlation updates
        self._return_history: dict[str, list[float]] = defaultdict(list)

    def calculate_position_size(
        self, request: BetSizingRequest
    ) -> BetSizingResult:
        """Calculate optimal position size using Kelly criterion.
        
        This method implements portfolio-aware bet sizing by:
        1. Calibrating probabilities
        2. Estimating correlations
        3. Optimizing portfolio allocation
        4. Applying fractional scaling
        5. Enforcing constraints
        
        Args:
            request: Bet sizing request.
        
        Returns:
            Bet sizing result with recommended position size.
        """
        try:
            # Initialize warnings list
            warnings: list[str] = []
            
            # Initialize edge_estimate (may be set later by enhanced edge estimation)
            edge_estimate = None
            
            # Extract signal information
            signal = request.signal
            market = request.market
            entry_price = request.entry_price
            account_equity = request.account_equity
            
            # Update peak equity tracking
            if self._peak_equity is None or account_equity > self._peak_equity:
                self._peak_equity = account_equity
            
            # Calculate current drawdown
            current_drawdown = self.fractional_scaler.calculate_current_drawdown(
                self._peak_equity or account_equity, account_equity
            )
            
            # Get strategy name for tracking
            strategy_name = signal.source or "unknown"
            
            # Get or estimate win probability
            win_prob = request.win_probability
            if win_prob is None:
                # Prefer strategy-provided edge (e.g. technical_pattern edge_estimate_for_sizing)
                edge_proxy = None
                if getattr(signal, "metadata", None) and isinstance(signal.metadata, dict):
                    edge_proxy = signal.metadata.get("edge_estimate_for_sizing")
                if edge_proxy is not None:
                    try:
                        edge_proxy = min(0.25, max(0.0, float(edge_proxy)))
                    except (TypeError, ValueError):
                        edge_proxy = signal.strength * 0.1
                else:
                    edge_proxy = signal.strength * 0.1
                # For LONG: prob = entry_price + edge; for SHORT: prob = 1 - entry_price + edge
                if signal.direction.value > 0:  # LONG
                    win_prob = float(entry_price) + edge_proxy
                else:  # SHORT
                    win_prob = 1.0 - float(entry_price) + edge_proxy
                win_prob = max(0.0, min(1.0, win_prob))
            
            # Calibrate probability (strategy_name already set above)
            logger.debug(
                "calibrating_probability",
                strategy_name=strategy_name,
                raw_probability=win_prob,
                strategy_confidence=request.strategy_confidence,
                win_probability_provided=request.win_probability is not None,
            )
            
            calibrated = self.probability_calibrator.calibrate(
                strategy_name=strategy_name,
                raw_probability=win_prob,
                strategy_confidence=request.strategy_confidence,
            )
            
            logger.debug(
                "probability_calibrated",
                strategy_name=strategy_name,
                raw_probability=win_prob,
                calibrated_probability=calibrated.probability,
                uncertainty=calibrated.uncertainty,
                sample_size=calibrated.sample_size,
            )
            
            # Record entry for CLV tracking
            bet_id_for_clv = f"{signal.market_id}_{signal.outcome_id}"
            self.clv_tracker.record_entry(
                bet_id=bet_id_for_clv,
                entry_price=entry_price,
                strategy_name=strategy_name,
            )
            
            # Analyze liquidity and calculate effective price
            # Determine order side from signal direction
            order_side = OrderSide.BUY if signal.direction.value > 0 else OrderSide.SELL

            liquidity_analysis = self.liquidity_analyzer.analyze_liquidity(
                order_size=account_equity * Decimal(str(self.config.max_bet_fraction)),  # Initial estimate
                orderbook=getattr(request, 'orderbook', None),
                side=order_side,
                base_price=entry_price,
            )
            
            # Calculate effective entry price (with slippage)
            effective_entry_price = entry_price + liquidity_analysis.slippage
            if signal.direction.value < 0:  # SHORT
                effective_entry_price = entry_price - liquidity_analysis.slippage

            # Transform SHORT to equivalent LONG-NO for Kelly sizing.
            # SHORT on YES at price c is economically identical to LONG on NO at price (1-c).
            # All Kelly math (edge, expected return, uncertainty) expects LONG semantics,
            # so we convert here. The order's actual execution price is unaffected.
            if signal.direction.value < 0:  # SHORT
                effective_entry_price = Decimal("1") - effective_entry_price
                logger.debug(
                    "short_to_long_no_transform",
                    market_id=signal.market_id,
                    original_yes_price=str(entry_price),
                    effective_no_price=str(effective_entry_price),
                )
            
            # Get maximum safe size from liquidity analysis
            max_safe_size = liquidity_analysis.max_safe_size
            
            # Detect current regime (Kelly-style: calm/volatile/crisis)
            current_regime = self.regime_detector.get_kelly_regime()
            
            # Get regime adjustment factor
            regime_adjustment = self.regime_detector.get_regime_adjustment(current_regime)

            # Set regime on correlation estimator BEFORE calculating correlations
            # This ensures regime-aware correlation adjustments are applied
            self.correlation_estimator.set_regime(current_regime)

            # Calculate total Kelly fraction across all active bets (needed for bankroll metrics)
            total_kelly_fraction = sum(b.current_fraction for b in self._active_bets.values())

            # Calculate bankroll metrics
            bankroll_metrics = self.bankroll_manager.calculate_bankroll_metrics(
                account_equity, total_kelly_fraction
            )
            
            # Create or update active bet
            bet_id = f"{signal.market_id}_{signal.outcome_id}"
            bet = ActiveBet(
                bet_id=bet_id,
                market_id=signal.market_id or "",
                outcome_id=signal.outcome_id or "",
                entry_price=effective_entry_price,  # Use effective price with slippage
                calibrated_probability=calibrated.probability,
                uncertainty=calibrated.uncertainty,
                expected_payoff=self._calculate_expected_payoff(
                    effective_entry_price, calibrated.probability
                ),
                current_fraction=0.0,
                entry_time=signal.timestamp,
                strategy_confidence=request.strategy_confidence,
                category=market.category if market else None,
                strategy_name=strategy_name,
            )
            
            # Store market
            if market:
                self._markets[market.id] = market
            
            # Get all active bets (including this new one)
            active_bets_list = list(self._active_bets.values())
            if bet_id not in self._active_bets:
                active_bets_list.append(bet)
            
            # Estimate correlation matrix (with caching)
            correlation_matrix = self._get_correlation_matrix(active_bets_list)
            
            # Estimate variances
            variances = self.correlation_estimator.estimate_variance_vector(
                active_bets_list
            )

            # Apply regime-based variance adjustment
            # In volatile/crisis regimes, increase variance estimates for more conservative sizing
            regime_variance_multipliers = {
                "calm": 1.0,
                "volatile": 1.3,  # 30% higher variance estimate
                "crisis": 1.6,   # 60% higher variance estimate
            }
            variance_multiplier = regime_variance_multipliers.get(current_regime, 1.0)
            if variance_multiplier != 1.0:
                variances = variances * variance_multiplier
                logger.debug(
                    "regime_variance_adjustment",
                    regime=current_regime,
                    multiplier=variance_multiplier,
                )

            # Optimize portfolio
            optimal_fractions = self.portfolio_optimizer.optimize(
                active_bets_list, correlation_matrix, variances
            )
            
            # Find fraction for this bet
            bet_index = next(
                (
                    i
                    for i, b in enumerate(active_bets_list)
                    if b.bet_id == bet_id
                ),
                len(active_bets_list) - 1,
            )
            
            if bet_index < len(optimal_fractions):
                kelly_fraction = float(optimal_fractions[bet_index])
            else:
                # Fallback: calculate robust Kelly (with confidence intervals)
                robust_kelly_result = self.robust_kelly.calculate_robust_kelly(
                    bet, calibrated
                )
                # Use conservative estimate (lower bound)
                kelly_fraction = robust_kelly_result.conservative_fraction(
                    safety_factor=1.0  # Will be scaled by base_fraction later
                )
            
            # Apply fractional scaling
            scaled_fraction = self.fractional_scaler.scale_kelly_fraction(
                kelly_fraction=kelly_fraction,
                uncertainty=calibrated.uncertainty,
                strategy_confidence=request.strategy_confidence,
                current_drawdown=current_drawdown,
            )
            
            # Apply regime-based adjustment
            scaled_fraction = scaled_fraction * regime_adjustment

            # Agent 07: efficiency-aware sizing (scale by priority when present)
            if getattr(self.config, "use_efficiency_aware_sizing", False) and getattr(
                request, "priority", None
            ) is not None:
                priority = float(request.priority)
                priority = max(0.0, min(1.0, priority))
                scaled_fraction = scaled_fraction * priority
                logger.debug(
                    "efficiency_aware_sizing",
                    market_id=market.id,
                    priority=priority,
                    scaled_fraction_after=scaled_fraction,
                )

            # Strategy-reported regime size multiplier (e.g. MarketEfficiencyStrategy SEMI_EFFICIENT)
            if getattr(request, "regime_size_multiplier", None) is not None:
                try:
                    rsm = max(0.0, min(1.0, float(request.regime_size_multiplier)))
                    scaled_fraction = scaled_fraction * rsm
                    logger.debug(
                        "regime_size_multiplier_applied",
                        market_id=market.id,
                        regime_size_multiplier=rsm,
                        scaled_fraction_after=scaled_fraction,
                    )
                except (TypeError, ValueError):
                    pass
            
            # Apply liquidity-based adjustment (Tier system)
            liquidity_tier = self.liquidity_classifier.classify_market(market)
            tier_warnings = []
            
            if liquidity_tier.value != "filter":  # Don't filter in Kelly, just adjust
                # Calculate spread cost if available
                spread_cost = 0.0
                if hasattr(request, 'bid_price') and hasattr(request, 'ask_price'):
                    if request.bid_price and request.ask_price:
                        mid = (float(request.bid_price) + float(request.ask_price)) / 2
                        if mid > 0:
                            spread_cost = (float(request.ask_price) - float(request.bid_price)) / mid
                
                # Adjust Kelly for liquidity tier
                scaled_fraction, tier_warnings = self.liquidity_classifier.adjust_kelly_for_liquidity(
                    base_kelly_fraction=scaled_fraction,
                    tier=liquidity_tier,
                    market_liquidity=market.liquidity if market.liquidity else market.volume_24h,
                    spread_cost=spread_cost,
                )
                
                warnings.extend(tier_warnings)
                
                logger.debug(
                    "liquidity_adjustment_applied",
                    market_id=market.id,
                    liquidity_tier=liquidity_tier.value,
                    liquidity=str(market.liquidity) if market.liquidity else str(market.volume_24h),
                    spread_cost=f"{spread_cost:.2%}",
                    final_kelly=f"{scaled_fraction:.3f}",
                )
            else:
                # Market in FILTER tier - set Kelly to 0
                scaled_fraction = 0.0
                warnings.append(f"Market filtered due to very low liquidity (< $500)")
                logger.warning(
                    "market_filtered_by_liquidity",
                    market_id=market.id,
                    liquidity=str(market.liquidity) if market.liquidity else str(market.volume_24h),
                )
            
            # Enforce constraints
            constraint_result = self.constraint_enforcer.enforce_constraints(
                kelly_fractions=optimal_fractions,
                active_bets=active_bets_list,
                account_equity=account_equity,
                correlation_matrix=correlation_matrix,
                current_drawdown=current_drawdown,
            )
            
            # Get constrained fraction for this bet
            if bet_index < len(constraint_result.adjusted_fractions):
                final_fraction = float(constraint_result.adjusted_fractions[bet_index])
            else:
                final_fraction = scaled_fraction
            
            logger.debug(
                "position_size_calculation",
                market_id=market.id,
                outcome_id=signal.outcome_id,
                kelly_fraction=kelly_fraction,
                scaled_fraction=scaled_fraction,
                final_fraction=final_fraction,
                constraint_violations=len(constraint_result.violations),
            )
            
            # Agent 11: Portfolio variance check (marginal approach)
            # Instead of penalizing new bets for existing portfolio variance,
            # check how much variance the NEW bet adds and scale accordingly.
            proposed_bet = ActiveBet(
                bet_id=bet.bet_id,
                market_id=bet.market_id,
                outcome_id=bet.outcome_id,
                entry_price=bet.entry_price,
                calibrated_probability=bet.calibrated_probability,
                uncertainty=bet.uncertainty,
                expected_payoff=bet.expected_payoff,
                current_fraction=final_fraction,
                entry_time=bet.entry_time,
                strategy_confidence=bet.strategy_confidence,
                category=bet.category,
                strategy_name=getattr(bet, "strategy_name", None),
                edge_estimate=bet.edge_estimate,
            )

            proposed_bets = [b for b in active_bets_list if b.bet_id != bet_id] + [proposed_bet]

            # Step 1: Calculate existing portfolio variance (new bet at weight 0)
            proposed_bet.current_fraction = 0.0
            existing_variance = self.portfolio_variance_calculator.calculate_portfolio_variance(
                positions=proposed_bets,
                correlations=correlation_matrix,
                variances=variances,
                bankroll=float(account_equity),
            )

            # Step 2: Calculate total variance with proposed bet at its fraction
            proposed_bet.current_fraction = final_fraction
            total_variance = self.portfolio_variance_calculator.calculate_portfolio_variance(
                positions=proposed_bets,
                correlations=correlation_matrix,
                variances=variances,
                bankroll=float(account_equity),
            )

            marginal_variance = total_variance - existing_variance
            max_var = self.config.max_portfolio_variance

            # Step 3: Scale new bet using marginal variance budget
            if total_variance > max_var and marginal_variance > 0:
                if existing_variance >= max_var:
                    # Existing portfolio already over budget — use per-bet budget
                    # so new bets aren't completely blocked by stale existing fractions
                    per_bet_budget = max_var / max(len(active_bets_list), 1)
                    if marginal_variance > per_bet_budget:
                        scale_factor = math.sqrt(per_bet_budget / marginal_variance)
                        original_fraction = final_fraction
                        final_fraction *= scale_factor

                        warnings.append(
                            f"Position scaled {scale_factor:.3f}x — marginal variance "
                            f"{marginal_variance:.4f} exceeds per-bet budget "
                            f"{per_bet_budget:.4f} (existing portfolio variance: "
                            f"{existing_variance:.4f})"
                        )
                else:
                    # Some budget remains — scale new bet to fill it
                    remaining_budget = max_var - existing_variance
                    if marginal_variance > remaining_budget:
                        scale_factor = math.sqrt(remaining_budget / marginal_variance)
                        original_fraction = final_fraction
                        final_fraction *= scale_factor

                        warnings.append(
                            f"Position scaled {scale_factor:.3f}x to fit remaining "
                            f"variance budget (marginal: {marginal_variance:.4f}, "
                            f"remaining: {remaining_budget:.4f})"
                        )

                logger.warning(
                    "portfolio_variance_check",
                    market_id=market.id,
                    existing_variance=existing_variance,
                    total_variance=total_variance,
                    marginal_variance=marginal_variance,
                    max_variance=max_var,
                    final_fraction=final_fraction,
                    n_active_bets=len(active_bets_list),
                )
            
            # Check for highly correlated positions
            corr_stats = self.portfolio_variance_calculator.count_highly_correlated_positions(
                positions=proposed_bets,
                correlations=correlation_matrix,
            )
            
            if corr_stats['total_pairs'] > self.config.max_correlated_positions:
                warnings.append(
                    f"Warning: {corr_stats['total_pairs']} highly correlated position pairs detected "
                    f"(threshold: {self.config.high_correlation_threshold:.2f})"
                )
            
            # Systemic Risk Analysis (Advanced Correlation Features)
            if getattr(self.config, 'enable_systemic_risk_checks', True):
                try:
                    # Build correlation network
                    active_market_ids = [b.market_id for b in proposed_bets]
                    network = self.systemic_risk_analyzer.build_correlation_network(
                        markets=active_market_ids,
                        correlation_matrix=correlation_matrix.matrix,
                    )
                    
                    # Calculate systemic importance
                    importance_scores = self.systemic_risk_analyzer.calculate_systemic_importance(network)
                    market_importance = importance_scores.get(market.id, 0.0)
                    
                    if market_importance > self.systemic_risk_analyzer.importance_threshold:
                        warnings.append(
                            f"High systemic importance: {market_importance:.2%} "
                            f"(market is highly interconnected with portfolio)"
                        )
                        logger.warning(
                            "high_systemic_importance_detected",
                            market_id=market.id,
                            importance_score=market_importance,
                        )
                    
                    # Check contagion risk
                    contagion_analysis = self.systemic_risk_analyzer.detect_contagion_risk(
                        G=network,
                        source_market=market.id,
                    )
                    
                    if contagion_analysis['contagion_score'] > self.systemic_risk_analyzer.contagion_threshold:
                        # High contagion risk: Scale down position
                        contagion_multiplier = getattr(self.config, 'systemic_risk_position_multiplier', 0.7)
                        original_fraction = final_fraction
                        final_fraction *= contagion_multiplier
                        
                        warnings.append(
                            f"Position reduced by {(1-contagion_multiplier)*100:.0f}% due to high contagion risk: "
                            f"{contagion_analysis['contagion_score']:.1%} of portfolio at risk. "
                            f"Direct contagion: {len(contagion_analysis['direct_contagion'])} markets, "
                            f"Indirect: {len(contagion_analysis['indirect_contagion'])} markets."
                        )
                        
                        logger.warning(
                            "high_contagion_risk_detected",
                            market_id=market.id,
                            contagion_score=contagion_analysis['contagion_score'],
                            direct_contagion_count=len(contagion_analysis['direct_contagion']),
                            indirect_contagion_count=len(contagion_analysis['indirect_contagion']),
                            original_fraction=original_fraction,
                            adjusted_fraction=final_fraction,
                        )
                    
                except Exception as e:
                    logger.error(
                        "systemic_risk_analysis_failed",
                        error=str(e),
                        market_id=market.id,
                    )
            
            # Calculate position size using effective price
            # CRITICAL: Guard against division by zero
            if effective_entry_price == 0 or effective_entry_price < Decimal("0.01"):
                logger.error(
                    "invalid_entry_price_for_position_sizing",
                    market_id=market.id,
                    effective_entry_price=str(effective_entry_price),
                    message="Entry price is zero or too close to zero - cannot calculate position size"
                )
                return PositionSizeResult(
                    shares=Decimal("0"),
                    capital=Decimal("0"),
                    kelly_fraction=final_fraction,
                    warnings=warnings + ["invalid_entry_price"],
                    metadata={
                        "reason": "invalid_entry_price",
                        "effective_entry_price": str(effective_entry_price),
                    }
                )

            position_size = Decimal(str(final_fraction)) * account_equity / effective_entry_price

            # Portfolio-level gross exposure check (prevents overleveraging)
            # This uses actual positions, not just Kelly fractions
            current_positions = getattr(request, 'current_positions', None) or {}
            if current_positions and account_equity > Decimal("0"):
                # Calculate current gross exposure from actual positions
                current_gross_exposure = Decimal("0")
                for pos in current_positions.values():
                    if pos.quantity and pos.current_price:
                        current_gross_exposure += abs(pos.quantity * pos.current_price)

                # Calculate new position's notional value
                new_position_notional = position_size * effective_entry_price

                # Max gross exposure is 100% of equity (no leverage in prediction markets)
                max_gross_exposure = account_equity * Decimal("1.0")

                # Check if adding this position would exceed max leverage
                proposed_gross = current_gross_exposure + new_position_notional
                if proposed_gross > max_gross_exposure:
                    # Calculate remaining capacity
                    remaining_capacity = max_gross_exposure - current_gross_exposure

                    if remaining_capacity <= Decimal("0"):
                        # Already at max leverage, reject position entirely
                        logger.info(
                            "position_rejected_max_leverage",
                            market_id=market.id,
                            current_gross_exposure=str(current_gross_exposure),
                            max_gross_exposure=str(max_gross_exposure),
                            account_equity=str(account_equity),
                            leverage=f"{float(current_gross_exposure / account_equity):.2f}",
                        )
                        position_size = Decimal("0")
                        warnings.append("max_portfolio_leverage_reached")
                    else:
                        # Scale down position to fit within remaining capacity
                        original_size = position_size
                        # remaining_capacity is in notional terms, convert to shares
                        position_size = remaining_capacity / effective_entry_price
                        position_size = max(Decimal("0"), position_size.quantize(Decimal("0.01")))

                        logger.info(
                            "position_scaled_for_leverage",
                            market_id=market.id,
                            original_size=str(original_size),
                            scaled_size=str(position_size),
                            current_gross_exposure=str(current_gross_exposure),
                            remaining_capacity=str(remaining_capacity),
                            leverage_before=f"{float(current_gross_exposure / account_equity):.2f}",
                        )
                        warnings.append(f"position_scaled_for_leverage")

            # Cap at maximum safe size from liquidity analysis
            if position_size > max_safe_size:
                position_size = max_safe_size
                warnings.append("position_capped_by_liquidity")
            
            # Apply tier-based position size cap (% of liquidity)
            tier_max_position = self.liquidity_classifier.get_max_position_size(
                tier=liquidity_tier,
                market_liquidity=market.liquidity if market.liquidity else market.volume_24h,
            )
            if position_size > tier_max_position:
                original_size = position_size
                position_size = tier_max_position
                warnings.append(
                    f"Position reduced from ${float(original_size):.2f} to ${float(tier_max_position):.2f} "
                    f"due to {liquidity_tier.value} tier liquidity cap"
                )
                logger.debug(
                    "position_capped_by_tier",
                    market_id=market.id,
                    tier=liquidity_tier.value,
                    original_size=str(original_size),
                    capped_size=str(tier_max_position),
                )
            
            # Tail-risk strategy caps (B1/B2): cap total capital and count for tail_risk_optionality*
            if strategy_name in _TAIL_STRATEGY_NAMES and (
                getattr(self.config, "max_tail_capital_pct", 0) > 0
                or getattr(self.config, "max_tail_positions", 0) > 0
            ):
                # Config with explicit None checking (0 means disabled, None uses default)
                tail_cap_pct = getattr(self.config, "max_tail_capital_pct", None)
                if tail_cap_pct is None:
                    tail_cap_pct = 0.10

                tail_max_pos = getattr(self.config, "max_tail_positions", None)
                if tail_max_pos is None:
                    tail_max_pos = 20

                tail_max_pos_pct = getattr(self.config, "max_tail_position_pct", None)
                if tail_max_pos_pct is None:
                    tail_max_pos_pct = 0.02
                # Current tail exposure (other bets only) as fraction of equity
                tail_exposure_frac = sum(
                    b.current_fraction
                    for b in self._active_bets.values()
                    if getattr(b, "strategy_name", None) in _TAIL_STRATEGY_NAMES and b.bet_id != bet_id
                )
                tail_count = sum(
                    1
                    for b in self._active_bets.values()
                    if getattr(b, "strategy_name", None) in _TAIL_STRATEGY_NAMES and b.bet_id != bet_id
                )
                # This bet's capital at risk (notional)
                this_bet_capital = float(position_size * effective_entry_price)
                equity_f = float(account_equity)
                if equity_f <= 0:
                    equity_f = 1.0
                # Cap by total tail capital
                if tail_cap_pct > 0:
                    room = max(0, (tail_cap_pct * equity_f) - (tail_exposure_frac * equity_f))
                    if this_bet_capital > room:
                        position_size = Decimal(str(min(float(position_size), room / float(effective_entry_price))))
                        warnings.append("tail_capital_cap")
                        logger.debug(
                            "tail_capital_cap_applied",
                            strategy=strategy_name,
                            tail_exposure_frac=tail_exposure_frac,
                            max_tail_capital_pct=tail_cap_pct,
                        )
                # Cap by max tail positions
                if tail_max_pos > 0 and tail_count >= tail_max_pos:
                    position_size = Decimal("0")
                    warnings.append("tail_positions_cap")
                    logger.debug(
                        "tail_positions_cap_applied",
                        strategy=strategy_name,
                        tail_count=tail_count,
                        max_tail_positions=tail_max_pos,
                    )
                # Per-position cap (max % of equity per single tail bet)
                if tail_max_pos_pct > 0 and equity_f > 0:
                    max_single = equity_f * tail_max_pos_pct
                    if float(position_size * effective_entry_price) > max_single:
                        position_size = Decimal(str(max_single / float(effective_entry_price)))
                        warnings.append("tail_position_pct_cap")
            
            # Enforce minimum bet size (0.1% of bankroll) and round to 2 decimal places
            min_bet_size = account_equity * Decimal("0.001")  # 0.1% minimum
            if position_size < min_bet_size:
                position_size = Decimal("0")
            else:
                # Round to 2 decimal places (lot size)
                position_size = position_size.quantize(Decimal("0.01"))
            
            if position_size == 0:
                warnings.append("position_below_minimum")
                # Zero out fraction so phantom bets don't inflate portfolio variance
                final_fraction = 0.0

            # Update active bet with final fraction and edge estimate
            bet.current_fraction = final_fraction
            if edge_estimate is not None:
                bet.edge_estimate = edge_estimate
            self._active_bets[bet_id] = bet
            
            # Calculate edge after fees
            edge_before_fees = bet.calculate_edge()
            edge_after_fees = bet.calculate_edge_after_fees(
                self.config.transaction_cost_rate
            )
            
            # Enhanced edge estimation (if enabled)
            if self._use_enhanced_edge:
                try:
                    # Calculate real-time volatility and bot activity
                    volatility = self.volatility_calc.calculate_volatility(
                        market_id=market.id,
                        lookback_days=30,
                    )
                    bot_activity = self.bot_detector.detect_bot_activity(
                        market_id=market.id,
                        orderbook=getattr(request, 'orderbook', None),
                    )
                    
                    edge_estimate = self.edge_integration.estimate_edge_for_bet(
                        strategy_name=strategy_name,
                        strategy_probability=calibrated.probability,
                        market=market,
                        entry_price=entry_price,
                        order_size=position_size,
                        regime=current_regime,
                        recent_bot_activity=bot_activity,
                        volatility=volatility,
                        efficiency_score=getattr(request, "efficiency_score", None),
                        market_regime=getattr(request, "market_regime", None),
                    )
                    
                    # Check if edge is reliable enough
                    if not edge_estimate.is_reliable(self.config.min_edge_confidence):
                        warnings.append("low_edge_confidence")
                        logger.warning(
                            "low_edge_confidence",
                            strategy=strategy_name,
                            confidence=edge_estimate.confidence_score,
                        )
                    
                    # Log enhanced edge info
                    logger.debug(
                        "enhanced_edge_estimate",
                        strategy=strategy_name,
                        raw_edge=f"{edge_estimate.raw_edge:.4f}",
                        adjusted_edge=f"{edge_estimate.adjusted_edge:.4f}",
                        conservative=f"{edge_estimate.lower_bound_95pct:.4f}",
                        confidence=f"{edge_estimate.confidence_score:.2f}",
                        sample_size=edge_estimate.sample_size,
                    )
                    
                    # CRITICAL FIX: Use edge estimate to adjust Kelly fraction
                    if self.config.use_conservative_edge and edge_estimate.confidence_score < 0.7:
                        original_kelly = kelly_fraction
                        kelly_fraction = self.edge_integration.adjust_kelly_for_edge_uncertainty(
                            kelly_fraction, edge_estimate
                        )

                        # Proportionally scale all downstream values to preserve
                        # confidence, regime, and liquidity adjustments from earlier stages.
                        if original_kelly > 0:
                            reduction_ratio = kelly_fraction / original_kelly
                            scaled_fraction *= reduction_ratio
                            final_fraction *= reduction_ratio

                        # Recalculate position_size with adjusted fraction
                        # (old position_size was computed from pre-adjustment final_fraction)
                        position_size = Decimal(str(final_fraction)) * account_equity / effective_entry_price
                        min_bet_size = account_equity * Decimal("0.001")
                        if position_size < min_bet_size:
                            position_size = Decimal("0")
                        else:
                            position_size = position_size.quantize(Decimal("0.01"))

                        logger.info(
                            "kelly_reduced_for_edge_uncertainty",
                            strategy=strategy_name,
                            original_kelly=f"{original_kelly:.4f}",
                            adjusted_kelly=f"{kelly_fraction:.4f}",
                            confidence=f"{edge_estimate.confidence_score:.2f}",
                            reduction_pct=f"{(1 - kelly_fraction/original_kelly)*100:.1f}%" if original_kelly > 0 else "N/A",
                        )

                except Exception as e:
                    logger.warning(
                        "enhanced_edge_estimation_failed",
                        error=str(e),
                        strategy=strategy_name,
                        exc_info=True,
                    )
                    edge_estimate = None
            else:
                edge_estimate = None
            
            # Calculate risk metrics
            risk_metrics = {
                "max_loss": float(position_size * effective_entry_price),
                "expected_return": float(
                    final_fraction * edge_after_fees * float(account_equity)
                ),
                "kelly_fraction_full": kelly_fraction,
                "kelly_fraction_scaled": scaled_fraction,
                "kelly_fraction_final": final_fraction,
                "uncertainty": calibrated.uncertainty,
                "calibration_method": calibrated.calibration_method,
                "edge_before_fees": edge_before_fees,
                "edge_after_fees": edge_after_fees,
                "transaction_cost_rate": self.config.transaction_cost_rate,
                "slippage": float(liquidity_analysis.slippage),
                "market_impact": float(liquidity_analysis.market_impact),
                "effective_entry_price": float(effective_entry_price),
                "base_entry_price": float(entry_price),
                "liquidity_utilization": liquidity_analysis.orderbook_depth_utilization,
                "max_safe_size": float(max_safe_size),
            }
            
            # Add enhanced edge metrics if available
            if edge_estimate is not None:
                risk_metrics.update({
                    "edge_raw_enhanced": edge_estimate.raw_edge,
                    "edge_adjusted_enhanced": edge_estimate.adjusted_edge,
                    "edge_conservative": edge_estimate.lower_bound_95pct,
                    "edge_mean": edge_estimate.mean,
                    "edge_optimistic": edge_estimate.upper_bound_95pct,
                    "edge_confidence": edge_estimate.confidence_score,
                    "edge_confidence_width": edge_estimate.confidence_width,
                    "cost_adjustment_enhanced": float(edge_estimate.cost_adjustment),
                    "regime_adjustment": edge_estimate.regime_adjustment,
                    "sample_adjustment": edge_estimate.sample_adjustment,
                    "edge_sample_size": edge_estimate.sample_size,
                    "edge_warnings": edge_estimate.warnings,
                })
            
            # Add warning if fees eliminate edge
            if edge_after_fees <= 0 and edge_before_fees > 0:
                warnings.append("fees_eliminate_edge")
            
            # Add warning if high slippage
            if liquidity_analysis.slippage > entry_price * Decimal("0.02"):  # >2% slippage
                warnings.append("high_slippage")
            
            # Add warning if low liquidity
            if liquidity_analysis.orderbook_depth_utilization > 0.5:  # >50% of orderbook
                warnings.append("low_liquidity")
            
            # Calculate tail risk metrics and adjust Kelly if needed
            # Skip if disabled in config (paper trading simplification)
            if self.config.enable_tail_risk_adjustment:
                try:
                    # Simulate returns for tail risk analysis
                    simulated_returns = np.array([
                        bet.expected_payoff if np.random.random() < calibrated.probability else -1.0
                        for _ in range(1000)
                    ])

                    tail_metrics = self.tail_risk_manager.calculate_tail_metrics(
                        simulated_returns, kelly_fraction
                    )

                    # Apply tail risk adjustment
                    tail_adjusted_kelly = self.tail_risk_manager.calculate_tail_adjusted_kelly(
                        kelly_fraction, tail_metrics
                    )

                    # Use the more conservative of the two
                    if tail_adjusted_kelly < kelly_fraction:
                        kelly_fraction = tail_adjusted_kelly
                        warnings.append("tail_risk_adjusted")

                    # Add tail risk metrics
                    risk_metrics.update({
                        "var_95": tail_metrics.var_95,
                        "cvar_95": tail_metrics.cvar_95,
                        "tail_index": tail_metrics.tail_index,
                        "is_fat_tailed": tail_metrics.is_fat_tailed,
                        "risk_of_ruin": tail_metrics.risk_of_ruin,
                    })
                except Exception as e:
                    logger.warning("tail_risk_calculation_failed", error=str(e))
            else:
                logger.debug("tail_risk_adjustment_disabled")
            
            # Generate additional warnings
            if calibrated.uncertainty > 0.3:
                warnings.append("high_uncertainty")
            if current_drawdown > 0.1:
                warnings.append("drawdown_active")
            if final_fraction < kelly_fraction * 0.5:
                warnings.append("heavily_constrained")
            warnings.extend(constraint_result.warnings)
            
            # Add bankroll metrics to risk_metrics
            risk_metrics.update({
                "bankroll_stage": bankroll_metrics.bankroll_stage,
                "kelly_number": bankroll_metrics.kelly_number,
                "growth_efficiency": bankroll_metrics.growth_efficiency,
                "regime": current_regime,
                "regime_adjustment": regime_adjustment,
            })
            
            # Record metrics
            kelly_metrics = KellyMetrics(
                kelly_fraction=kelly_fraction,
                kelly_fraction_used=final_fraction,
                position_size=position_size,
                edge_before_fees=edge_before_fees,
                edge_after_fees=edge_after_fees,
                calibrated_probability=calibrated.probability,
                probability_uncertainty=calibrated.uncertainty,
                slippage=liquidity_analysis.slippage,
                market_impact=liquidity_analysis.market_impact,
                effective_price=effective_entry_price,
                total_kelly_fraction=total_kelly_fraction,
                num_active_bets=len(active_bets_list),
                expected_return=float(final_fraction * edge_after_fees * float(account_equity)),
                bet_id=bet_id,
                strategy_name=strategy_name,
                market_id=signal.market_id or "",
                warnings=warnings,
            )
            
            # Add tail risk metrics if available
            if "var_95" in risk_metrics:
                kelly_metrics.var_95 = risk_metrics.get("var_95")
                kelly_metrics.cvar_95 = risk_metrics.get("cvar_95")
                kelly_metrics.tail_index = risk_metrics.get("tail_index")
                kelly_metrics.risk_of_ruin = risk_metrics.get("risk_of_ruin")
            
            self.metrics_collector.record_metrics(kelly_metrics)
            
            logger.info(
                "position_size_calculated",
                bet_id=bet_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                position_size=str(position_size),
                kelly_fraction=kelly_fraction,
                final_fraction=final_fraction,
                edge=bet.calculate_edge(),
                regime=current_regime,
                bankroll_stage=bankroll_metrics.bankroll_stage,
            )

            # Persist Kelly calculation history (non-blocking)
            if self.database and getattr(self.config, 'persist_kelly_history', True):
                try:
                    from polytrader.data.storage.repositories.kelly_history_repository import (
                        KellyBetSizingHistoryRepository,
                    )

                    with self.database.session() as session:
                        kelly_repo = KellyBetSizingHistoryRepository(session)
                        kelly_repo.create(
                            bet_id=bet_id,
                            market_id=signal.market_id,
                            outcome_id=signal.outcome_id,
                            raw_probability=Decimal(str(win_prob)),
                            calibrated_probability=Decimal(str(calibrated.probability)),
                            uncertainty=Decimal(str(calibrated.uncertainty)),
                            strategy_confidence=Decimal(str(request.strategy_confidence)),
                            entry_price=entry_price,
                            account_equity=account_equity,
                            kelly_fraction_full=Decimal(str(kelly_fraction)),
                            kelly_fraction_scaled=Decimal(str(scaled_fraction)),
                            kelly_fraction_final=Decimal(str(final_fraction)),
                            recommended_size=position_size,
                            calculation_method="kelly_portfolio",
                            risk_metrics=risk_metrics,
                            warnings={"warnings": warnings} if warnings else None,
                            calibration_method=calibrated.method if hasattr(calibrated, 'method') else None,
                        )
                        logger.debug(
                            "kelly_history_persisted",
                            bet_id=bet_id,
                            position_size=str(position_size),
                        )
                except Exception as e:
                    # Non-critical: log but don't fail position sizing
                    logger.warning(
                        "kelly_history_persistence_failed",
                        bet_id=bet_id,
                        error=str(e),
                    )

            return BetSizingResult(
                recommended_size=position_size,
                kelly_fraction=kelly_fraction,
                confidence_adjusted=scaled_fraction,
                risk_metrics=risk_metrics,
                calculation_method="kelly_portfolio",
                warnings=warnings,
            )
        
        except BetSizingError:
            # Re-raise bet sizing errors
            raise
        except NameError as e:
            # NameError indicates a bug in the code (undefined variable) - fail loudly
            logger.critical(
                "undefined_variable_in_kelly_engine",
                error=str(e),
                market_id=request.signal.market_id,
                exc_info=True,
            )
            raise BetSizingError(f"Critical bug in Kelly engine (undefined variable): {e}") from e
        except Exception as e:
            # NameError is handled above (fail loudly). Other exceptions return zero size
            # for operational resilience so the system can continue.
            logger.error(
                "bet_sizing_calculation_failed",
                error=str(e),
                market_id=request.signal.market_id,
                exc_info=True,
            )
            # For non-critical errors, return zero size with warning
            # This allows the system to continue operating
            logger.warning(
                "bet_sizing_fallback",
                error=str(e),
                market_id=request.signal.market_id,
            )
            return BetSizingResult(
                recommended_size=Decimal("0"),
                kelly_fraction=0.0,
                confidence_adjusted=0.0,
                risk_metrics={"error": str(e)},
                calculation_method="error_fallback",
                warnings=["calculation_error"],
            )

    def calculate_portfolio_allocation(
        self, requests: list[BetSizingRequest]
    ) -> dict[str, BetSizingResult]:
        """Calculate optimal allocation across portfolio of bets.
        
        Args:
            requests: List of bet sizing requests.
        
        Returns:
            Dictionary mapping bet_id -> BetSizingResult.
        """
        results = {}
        
        for request in requests:
            bet_id = f"{request.signal.market_id}_{request.signal.outcome_id}"
            result = self.calculate_position_size(request)
            results[bet_id] = result
        
        return results

    def update_active_bets(self, settled_bet_id: str) -> None:
        """Remove settled bet from active set.
        
        Args:
            settled_bet_id: Bet ID that was settled.
        """
        if settled_bet_id in self._active_bets:
            del self._active_bets[settled_bet_id]
            logger.debug("active_bet_removed", bet_id=settled_bet_id)

    def rebalance(self) -> None:
        """Trigger rebalancing of active bets."""
        # Check if rebalancing is needed
        should_rebalance, trigger = self.rebalancer.should_rebalance()
        
        if should_rebalance and trigger:
            logger.info("rebalancing_triggered", trigger=trigger.reason)
            # Rebalancing logic would go here
            # For now, just record it
            self.rebalancer.record_rebalance(trigger=trigger)

    def _calculate_expected_payoff(
        self, entry_price: Decimal, win_probability: float
    ) -> float:
        """Calculate expected payoff ratio.
        
        For binary bets: b = (1/price - 1) if win, -1 if lose
        
        Args:
            entry_price: Entry price.
            win_probability: Win probability.
        
        Returns:
            Expected payoff ratio.
        """
        price = float(entry_price)
        # CRITICAL: Guard against invalid prices for prediction markets
        # Prices must be in (0, 1) range - 0 would cause division by zero
        # and >= 1 is invalid for prediction markets
        if price <= 0 or price >= 1:
            logger.warning(
                "invalid_price_for_payoff_calculation",
                price=price,
                message="Price must be in range (0, 1) for prediction markets"
            )
            return 0.0

        win_payoff = (1.0 - price) / price
        loss_payoff = -1.0

        expected = win_probability * win_payoff + (1 - win_probability) * loss_payoff
        return expected

    def update_bet_settlement(
        self,
        bet_id: str,
        closing_price: Decimal,
        was_profitable: bool,
        final_return: float,
    ) -> None:
        """Update bet settlement and update tracking systems.
        
        Args:
            bet_id: Bet identifier.
            closing_price: Closing line price.
            was_profitable: Whether bet was profitable.
            final_return: Final return (e.g., 0.5 for 50% gain, -1.0 for 100% loss).
        """
        # Update CLV tracker
        bet = self._active_bets.get(bet_id)
        strategy_name = None
        if bet:
            # Try to get strategy name from bet
            strategy_name = getattr(bet, 'strategy_name', None)
            self.clv_tracker.update_closing_line(
                bet_id=bet_id,
                closing_price=closing_price,
                strategy_name=strategy_name,
            )
        
        # Update return history for correlation estimation
        if bet_id in self._active_bets:
            self._return_history[bet_id].append(final_return)
            # Keep only recent returns
            if len(self._return_history[bet_id]) > 100:
                self._return_history[bet_id] = self._return_history[bet_id][-100:]
        
        # Update correlation matrix from returns
        if len(self._return_history) >= 2:
            updated_matrix = self.correlation_estimator.update_correlations_from_returns(
                self._return_history
            )
            if updated_matrix.bet_ids:
                self._correlation_cache = updated_matrix
        
        # Update regime detector
        if self._return_history:
            # Aggregate returns for regime detection
            market_returns = {}
            for bid, returns in self._return_history.items():
                if returns:
                    market_returns[bid] = returns
            if market_returns:
                self.regime_detector.detect_regime_from_returns(market_returns)
        
        # Remove from active bets
        if bet_id in self._active_bets:
            del self._active_bets[bet_id]

        # Prune stale return history to prevent memory accumulation
        # Keep history for active bets only (closed bets no longer needed for correlation)
        active_bet_ids = set(self._active_bets.keys())
        stale_history_keys = set(self._return_history.keys()) - active_bet_ids
        for key in stale_history_keys:
            del self._return_history[key]

        # Also prune the correlation estimator's history
        self.correlation_estimator.prune_stale_return_history(active_bet_ids)

        logger.info(
            "bet_settled",
            bet_id=bet_id,
            closing_price=closing_price,
            was_profitable=was_profitable,
            final_return=final_return,
            pruned_history_count=len(stale_history_keys),
        )
    
    def _get_correlation_matrix(
        self, active_bets: list[ActiveBet]
    ) -> CorrelationMatrix:
        """Get correlation matrix with caching.

        Tries sources in order:
        1. Local cache (if fresh and bet set unchanged)
        2. CorrelationMonitorService cache (batch-computed, no per-pair DB queries)
        3. Full recalculation via CorrelationEstimator (fallback)

        Args:
            active_bets: List of active bets.

        Returns:
            Correlation matrix.
        """
        cache_ttl = timedelta(seconds=self.config.correlation_cache_ttl_seconds)
        now = datetime.now(timezone.utc)
        current_bet_ids = {bet.bet_id for bet in active_bets}

        # 1. Check local cache validity
        if (
            self._correlation_cache is not None
            and self._correlation_cache_time is not None
            and (now - self._correlation_cache_time) < cache_ttl
        ):
            cached_bet_ids = set(self._correlation_cache.bet_ids)

            if cached_bet_ids == current_bet_ids:
                # Apply time decay to cached matrix
                hours_elapsed = (now - self._correlation_cache_time).total_seconds() / 3600
                self._correlation_cache.apply_time_decay(hours_elapsed)
                return self._correlation_cache

        # 2. Try CorrelationMonitorService batch cache (avoids per-pair DB queries)
        if self.correlation_monitor is not None:
            monitor_matrix = self.correlation_monitor.get_cached_correlations()
            if monitor_matrix is not None and not self.correlation_monitor.is_cache_stale():
                monitor_bet_ids = set(monitor_matrix.bet_ids)
                if current_bet_ids.issubset(monitor_bet_ids):
                    # Monitor has all our bets — extract the sub-matrix
                    correlation_matrix = self._extract_submatrix(
                        monitor_matrix, active_bets,
                    )
                    self._correlation_cache = correlation_matrix
                    self._correlation_cache_time = now
                    logger.debug(
                        "correlation_matrix_from_monitor_cache",
                        n_bets=len(active_bets),
                        monitor_bets=len(monitor_bet_ids),
                    )
                    return correlation_matrix

        # 3. Fallback: full recalculation
        correlation_matrix = self.correlation_estimator.estimate_correlation_matrix(
            active_bets, self._markets
        )

        # Update cache
        self._correlation_cache = correlation_matrix
        self._correlation_cache_time = now

        return correlation_matrix

    @staticmethod
    def _extract_submatrix(
        full_matrix: CorrelationMatrix,
        active_bets: list[ActiveBet],
    ) -> CorrelationMatrix:
        """Extract sub-matrix for active bets from a larger cached matrix.

        Args:
            full_matrix: The full correlation matrix from the monitor.
            active_bets: The bets we need correlations for.

        Returns:
            A new CorrelationMatrix with only the requested bets.
        """
        bet_ids = [bet.bet_id for bet in active_bets]
        n = len(bet_ids)

        if n == 0:
            return CorrelationMatrix(
                bet_ids=[],
                matrix=np.empty((0, 0)),
                last_updated=full_matrix.last_updated,
                decay_factor=full_matrix.decay_factor,
            )

        # Build index mapping from full matrix
        indices = [full_matrix._bet_id_index[bid] for bid in bet_ids]
        sub_matrix = full_matrix.matrix[np.ix_(indices, indices)]

        return CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=sub_matrix.copy(),
            last_updated=full_matrix.last_updated,
            decay_factor=full_matrix.decay_factor,
        )
    
    def get_metrics(self):
        """Get metrics collector for observability.
        
        Returns:
            MetricsCollector instance with recorded Kelly metrics.
        """
        return self.metrics_collector
    
    def get_bankroll_metrics(self, current_equity: Decimal):
        """Get current bankroll metrics.

        Args:
            current_equity: Current account equity.

        Returns:
            BankrollMetrics with current bankroll state.
        """
        # Calculate total Kelly fraction from active bets
        total_kelly_fraction = sum(b.current_fraction for b in self._active_bets.values())

        return self.bankroll_manager.calculate_bankroll_metrics(
            current_equity, total_kelly_fraction
        )
    
    def get_current_regime(self) -> str:
        """Get current market regime.
        
        Returns:
            Current regime: "calm", "volatile", or "crisis".
        """
        return self.regime_detector.get_kelly_regime()
