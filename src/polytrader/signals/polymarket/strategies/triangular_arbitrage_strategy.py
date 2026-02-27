"""
Triangular and multi-leg arbitrage detection strategy.

Detects arbitrage opportunities across related markets where logical
constraints are violated or multi-market probabilities don't reconcile.

Example opportunities:
- Market A: "Team X wins championship" @ 30%
  Market B: "Team X makes playoffs" @ 25%
  → Logical violation: P(championship) > P(playoffs)
  → Arbitrage: Sell championship, buy playoffs

- Market A: "Candidate A wins" @ 60%
  Market B: "Candidate B wins" @ 55%
  Market C: "Other wins" @ 10%
  → Sum = 125% (overpriced)
  → Arbitrage: Sell all three markets
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.market_relationship_graph import (
    MarketRelationshipGraph,
)
from polytrader.risk.polymarket.edge_decay_model import EdgeDecayModel

logger = get_logger(__name__)


class TriangularArbitrageStrategy(BaseStrategy):
    """
    Triangular and multi-leg arbitrage detection strategy.
    
    Identifies arbitrage across related markets:
    - Logical constraint violations (subset, mutex)
    - Multi-market probability sum deviations
    - Correlation-based mispricings
    
    Key advantage: Higher edge (5-15% vs 1-3% for statistical arbitrage)
    and lower competition (most bots miss these).
    
    Example:
        ```python
        strategy = TriangularArbitrageStrategy(
            min_edge=Decimal("0.03"),  # 3% minimum edge
            min_liquidity=Decimal("5000"),
        )
        
        # Analyze market cluster
        result = strategy.analyze_cluster(
            markets=[market_a, market_b, market_c],
            market_data_dict={
                market_a.id: market_data_a,
                market_b.id: market_data_b,
                market_c.id: market_data_c,
            },
            context=context,
        )
        ```
    """
    
    def __init__(
        self,
        min_edge: Decimal = Decimal("0.03"),
        min_liquidity: Decimal = Decimal("500"),  # Reduced from 5000 for more market coverage
        max_markets_per_cluster: int = 5,
        min_confidence_for_logical: float = 0.8,
    ):
        """
        Initialize triangular arbitrage strategy.
        
        Args:
            min_edge: Minimum edge to trade (default 3%).
            min_liquidity: Minimum liquidity per market.
            max_markets_per_cluster: Maximum markets in arbitrage cluster.
            min_confidence_for_logical: Minimum confidence for logical relationships.
        """
        super().__init__()
        self.min_edge = min_edge
        self.min_liquidity = min_liquidity
        self.max_markets_per_cluster = max_markets_per_cluster
        self.min_confidence_for_logical = min_confidence_for_logical
        self.relationship_graph = MarketRelationshipGraph()
        self._edge_decay_model = EdgeDecayModel()
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "triangular_arbitrage"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """
        Analyze single market (not used for triangular arbitrage).
        
        Triangular arbitrage requires analyzing multiple related markets.
        Use analyze_cluster() instead.
        """
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            market_conditions={"note": "use_analyze_cluster"},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )
    
    def analyze_cluster(
        self,
        markets: list,
        market_data_dict: dict[str, MarketData],
        context: StrategyContext,
    ) -> StrategyResult:
        """
        Analyze cluster of related markets for triangular arbitrage.
        
        Args:
            markets: List of related markets to analyze.
            market_data_dict: Dictionary mapping market_id to MarketData.
            context: Strategy context.
        
        Returns:
            StrategyResult with signals for arbitrage opportunities.
        """
        if len(markets) < 2:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "insufficient_markets"},
                metadata={},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Build relationship graph
        for market in markets:
            self.relationship_graph.add_market(
                market_id=market.id,
                question=market.question if hasattr(market, 'question') else "",
                category=market.category if hasattr(market, 'category') else None,
            )
        
        # Detect relationships
        relationships = self.relationship_graph.detect_relationships()
        
        if not relationships:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"note": "no_relationships_detected"},
                metadata={"num_markets": len(markets)},
                timestamp=datetime.now(timezone.utc),
            )
        
        # Build logical constraints
        constraints = self.relationship_graph.build_logical_constraints()
        
        # Extract market prices
        market_prices = {}
        for market in markets:
            if market.id in market_data_dict:
                market_data = market_data_dict[market.id]
                if market_data.all_outcomes and len(market_data.all_outcomes) > 0:
                    # Use first outcome price as market probability
                    market_prices[market.id] = market_data.all_outcomes[0].price
        
        # Find arbitrage cycles
        opportunities = self.relationship_graph.find_arbitrage_cycles(market_prices)
        
        if not opportunities:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"position": "no_arbitrage"},
                metadata={
                    "num_markets": len(markets),
                    "num_relationships": len(relationships),
                    "num_constraints": len(constraints),
                },
                timestamp=datetime.now(timezone.utc),
            )
        
        # Generate signals for best opportunity
        best_opportunity = max(opportunities, key=lambda o: o["edge_estimate"])
        
        # Filter by minimum edge
        if Decimal(str(best_opportunity["edge_estimate"])) < self.min_edge:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"filtered": True, "reason": "edge_too_small"},
                metadata={
                    "best_edge": best_opportunity["edge_estimate"],
                    "min_edge": str(self.min_edge),
                },
                timestamp=datetime.now(timezone.utc),
            )
        
        # Generate signals based on opportunity type
        signals = self._generate_signals_for_opportunity(
            opportunity=best_opportunity,
            markets_dict={m.id: m for m in markets},
        )
        
        # Calculate confidence
        edge = Decimal(str(best_opportunity["edge_estimate"]))
        confidence = min(1.0, float(edge) * 10.0)  # Scale edge to confidence
        
        # Boost confidence for logical constraints (high reliability)
        if best_opportunity["type"] == "logical_subset_violation":
            confidence = min(1.0, confidence * 1.3)
        
        logger.info(
            "triangular_arbitrage_detected",
            opportunity_type=best_opportunity["type"],
            markets_involved=best_opportunity["markets"],
            edge_estimate=best_opportunity["edge_estimate"],
            num_signals=len(signals),
            confidence=confidence,
        )
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={
                "arbitrage_detected": True,
                "opportunity_type": best_opportunity["type"],
                "edge_estimate": best_opportunity["edge_estimate"],
            },
            metadata={
                "opportunity": best_opportunity,
                "num_markets": len(markets),
                "num_relationships": len(relationships),
                "num_opportunities": len(opportunities),
            },
            timestamp=datetime.now(timezone.utc),
        )
    
    def _generate_signals_for_opportunity(
        self,
        opportunity: dict,
        markets_dict: dict[str, any],
    ) -> list[Signal]:
        """Generate trading signals for arbitrage opportunity."""
        
        signals = []
        involved_markets = opportunity["markets"]
        
        edge_estimate = opportunity.get("edge_estimate", 0.03)

        if opportunity["type"] == "logical_subset_violation":
            # P(A) > P(B) but A implies B
            # Trade: Sell A (overpriced), Buy B (underpriced)
            market_a_id = involved_markets[0]
            market_b_id = involved_markets[1]

            # Sell signal for market A
            fv_a = self.estimate_fair_value(0.5, SignalDirection.SHORT, 0.8, edge_estimate=abs(float(edge_estimate)))
            signals.append(Signal(
                market_id=market_a_id,
                outcome_id=f"{market_a_id}_yes",  # Assume yes outcome
                direction=SignalDirection.SHORT,
                strength=0.8,
                source=self.name,
                metadata={
                    "arbitrage_type": "triangular_logical",
                    "opportunity_type": opportunity["type"],
                    "edge": edge_estimate,
                    "explanation": opportunity["explanation"],
                    "trade_leg": "short_overpriced",
                    "fair_value": str(fv_a),
                },
            ))

            # Buy signal for market B
            fv_b = self.estimate_fair_value(0.5, SignalDirection.LONG, 0.8, edge_estimate=abs(float(edge_estimate)))
            signals.append(Signal(
                market_id=market_b_id,
                outcome_id=f"{market_b_id}_yes",
                direction=SignalDirection.LONG,
                strength=0.8,
                source=self.name,
                metadata={
                    "arbitrage_type": "triangular_logical",
                    "opportunity_type": opportunity["type"],
                    "edge": edge_estimate,
                    "explanation": opportunity["explanation"],
                    "trade_leg": "long_underpriced",
                    "fair_value": str(fv_b),
                },
            ))

        elif opportunity["type"] == "mutex_overpriced":
            # P(A) + P(B) > 1 but A and B are mutually exclusive
            # Trade: Sell both A and B
            for market_id in involved_markets:
                fv = self.estimate_fair_value(0.5, SignalDirection.SHORT, 0.8, edge_estimate=abs(float(edge_estimate)))
                signals.append(Signal(
                    market_id=market_id,
                    outcome_id=f"{market_id}_yes",
                    direction=SignalDirection.SHORT,
                    strength=0.8,
                    source=self.name,
                    metadata={
                        "arbitrage_type": "triangular_mutex",
                        "opportunity_type": opportunity["type"],
                        "edge": edge_estimate,
                        "explanation": opportunity["explanation"],
                        "trade_leg": "short_overpriced_basket",
                        "fair_value": str(fv),
                    },
                ))
        
        return signals
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """
        Define risk controls for triangular arbitrage positions.

        Uses EdgeDecayModel for type-consistent, volatility-adjusted stops and exits.
        """
        entry_edge = (
            Decimal(str(signal.metadata.get("edge", "0.03")))
            if signal.metadata
            else Decimal("0.03")
        )
        market_volatility = None
        if signal.metadata and signal.metadata.get("market_volatility") is not None:
            market_volatility = Decimal(str(signal.metadata["market_volatility"]))

        controls = self._edge_decay_model.calculate_optimal_risk_controls(
            arbitrage_type="triangular",
            entry_edge=entry_edge,
            market_volatility=market_volatility,
            signal_metadata=signal.metadata,
        )

        result = [
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-float(controls.stop_loss_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=float(controls.take_profit_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=controls.time_exit_at,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
            ),
        ]
        if controls.trailing_stop_pct is not None:
            result.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TRAILING_STOP,
                    trigger_pnl_pct=-float(controls.trailing_stop_pct),
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                )
            )
        logger.debug(
            "edge_decay_risk_controls_applied",
            market_id=signal.market_id,
            arbitrage_type="triangular",
            entry_edge=str(entry_edge),
            stop_loss_pct=str(controls.stop_loss_pct),
            take_profit_pct=str(controls.take_profit_pct),
            urgency=controls.urgency,
        )
        return result