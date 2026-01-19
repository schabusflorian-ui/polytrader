"""
Line Shopping.

Compares prices across markets/outcomes to find best execution prices
and detect arbitrage opportunities.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide
from polytrader.data.storage import Database, MarketRepository, OutcomeRepository, OrderbookSnapshotRepository, get_database
from polytrader.risk.polymarket.edge_calculator import EdgeCalculator

logger = get_logger(__name__)


@dataclass
class PriceComparison:
    """Price comparison result for a market/outcome."""

    market_id: str
    """Market ID."""

    outcome_id: str
    """Outcome ID."""

    best_bid_price: Optional[Decimal]
    """Best bid price available."""

    best_ask_price: Optional[Decimal]
    """Best ask price available."""

    midpoint: Optional[Decimal]
    """Midpoint price."""

    spread: Optional[Decimal]
    """Spread (ask - bid)."""

    liquidity: Optional[Decimal]
    """Available liquidity."""

    orderbook: Optional[OrderbookSnapshot]
    """Orderbook snapshot."""


@dataclass
class BestExecution:
    """Best execution price found."""

    market_id: str
    """Market ID with best price."""

    outcome_id: str
    """Outcome ID with best price."""

    best_price: Decimal
    """Best execution price."""

    price_improvement_bps: float
    """Price improvement in basis points vs. original."""

    liquidity: Optional[Decimal]
    """Available liquidity at best price."""

    is_arbitrage: bool
    """Whether this is an arbitrage opportunity."""


@dataclass
class ArbitrageOpportunity:
    """Arbitrage opportunity detected."""

    market_a_id: str
    """First market ID."""

    outcome_a_id: str
    """First outcome ID."""

    market_b_id: str
    """Second market ID."""

    outcome_b_id: str
    """Second outcome ID."""

    buy_price: Decimal
    """Price to buy at."""

    sell_price: Decimal
    """Price to sell at."""

    profit_bps: float
    """Profit in basis points (risk-free)."""

    liquidity: Decimal
    """Available liquidity (minimum of both sides)."""


class LineShopper:
    """Find best execution prices across markets.
    
    Implements:
    - Price comparison across markets/outcomes
    - Best execution price finding
    - Arbitrage detection
    - Cross-market value finding
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        min_arbitrage_profit_bps: float = 10.0,  # Minimum 0.1% profit
        max_price_difference_bps: float = 50.0,  # Consider markets within 0.5%
    ):
        """Initialize line shopper.
        
        Args:
            database: Database instance (uses global if None).
            min_arbitrage_profit_bps: Minimum profit in bps to consider arbitrage.
            max_price_difference_bps: Maximum price difference to consider markets equivalent.
        """
        self.database = database or get_database()
        self.min_arbitrage_profit_bps = min_arbitrage_profit_bps
        self.max_price_difference_bps = max_price_difference_bps
        self.edge_calculator = EdgeCalculator()

    def find_best_execution(
        self,
        order: Order,
        target_market: Market,
        compare_markets: Optional[list[Market]] = None,
    ) -> Optional[BestExecution]:
        """Find best execution price for an order.
        
        Args:
            order: Order to find best execution for.
            target_market: Target market (original market).
            compare_markets: Optional list of markets to compare (searches all if None).
        
        Returns:
            BestExecution with best price found, or None if no better price.
        """
        # Get price comparison for target market
        target_comparison = self._get_price_comparison(
            target_market.id, order.outcome_id
        )

        if not target_comparison:
            logger.warning(
                "no_price_data_for_target",
                market_id=target_market.id,
                outcome_id=order.outcome_id,
            )
            return None

        # Get reference price (best available in target market)
        if order.side == OrderSide.BUY:
            reference_price = target_comparison.best_ask_price or target_comparison.midpoint
        else:  # SELL
            reference_price = target_comparison.best_bid_price or target_comparison.midpoint

        if reference_price is None:
            return None

        # Find comparable markets if not provided
        if compare_markets is None:
            compare_markets = self._find_comparable_markets(target_market)

        # Compare prices across markets
        best_price = reference_price
        best_market_id = target_market.id
        best_outcome_id = order.outcome_id
        best_liquidity = target_comparison.liquidity

        for market in compare_markets:
            if market.id == target_market.id:
                continue  # Skip target market

            # Try to find equivalent outcome
            outcome_id = self._find_equivalent_outcome(market, order.outcome_id, target_market)
            if not outcome_id:
                continue

            comparison = self._get_price_comparison(market.id, outcome_id)
            if not comparison:
                continue

            # Get best price for this side
            if order.side == OrderSide.BUY:
                candidate_price = comparison.best_ask_price or comparison.midpoint
            else:  # SELL
                candidate_price = comparison.best_bid_price or comparison.midpoint

            if candidate_price is None:
                continue

            # Check if this is better
            if order.side == OrderSide.BUY:
                # For BUY, lower price is better
                is_better = candidate_price < best_price
            else:  # SELL
                # For SELL, higher price is better
                is_better = candidate_price > best_price

            if is_better:
                best_price = candidate_price
                best_market_id = market.id
                best_outcome_id = outcome_id
                best_liquidity = comparison.liquidity

        # Calculate price improvement
        if order.side == OrderSide.BUY:
            price_improvement = float((reference_price - best_price) / reference_price * 10000)
        else:  # SELL
            price_improvement = float((best_price - reference_price) / reference_price * 10000)

        # Only return if there's meaningful improvement
        if price_improvement < 1.0:  # Less than 1 bps improvement
            return None

        # Check if this is an arbitrage opportunity
        is_arbitrage = price_improvement >= self.min_arbitrage_profit_bps

        logger.info(
            "best_execution_found",
            order_id=order.id,
            original_market=target_market.id,
            best_market=best_market_id,
            price_improvement_bps=price_improvement,
            is_arbitrage=is_arbitrage,
        )

        return BestExecution(
            market_id=best_market_id,
            outcome_id=best_outcome_id,
            best_price=best_price,
            price_improvement_bps=price_improvement,
            liquidity=best_liquidity,
            is_arbitrage=is_arbitrage,
        )

    def detect_arbitrage(
        self,
        market_a: Market,
        outcome_a_id: str,
        market_b: Market,
        outcome_b_id: str,
    ) -> Optional[ArbitrageOpportunity]:
        """Detect arbitrage opportunity between two markets.
        
        Args:
            market_a: First market.
            outcome_a_id: First outcome ID.
            market_b: Second market.
            outcome_b_id: Second outcome ID.
        
        Returns:
            ArbitrageOpportunity if found, None otherwise.
        """
        # Get price comparisons
        comparison_a = self._get_price_comparison(market_a.id, outcome_a_id)
        comparison_b = self._get_price_comparison(market_b.id, outcome_b_id)

        if not comparison_a or not comparison_b:
            return None

        # Check if we can buy in one market and sell in another
        # For binary markets, if we buy YES in market A and sell YES in market B,
        # we need: buy_price_A + sell_price_B < 1.0 (risk-free profit)

        # Try both directions
        # Direction 1: Buy A, Sell B
        if comparison_a.best_ask_price and comparison_b.best_bid_price:
            buy_price_a = comparison_a.best_ask_price
            sell_price_b = comparison_b.best_bid_price
            total_cost = buy_price_a + (Decimal("1") - sell_price_b)  # Cost to lock in profit

            if total_cost < Decimal("1"):
                profit = Decimal("1") - total_cost
                profit_bps = float(profit * 10000)

                if profit_bps >= self.min_arbitrage_profit_bps:
                    liquidity = min(
                        comparison_a.liquidity or Decimal("0"),
                        comparison_b.liquidity or Decimal("0"),
                    )

                    return ArbitrageOpportunity(
                        market_a_id=market_a.id,
                        outcome_a_id=outcome_a_id,
                        market_b_id=market_b.id,
                        outcome_b_id=outcome_b_id,
                        buy_price=buy_price_a,
                        sell_price=sell_price_b,
                        profit_bps=profit_bps,
                        liquidity=liquidity,
                    )

        # Direction 2: Buy B, Sell A
        if comparison_b.best_ask_price and comparison_a.best_bid_price:
            buy_price_b = comparison_b.best_ask_price
            sell_price_a = comparison_a.best_bid_price
            total_cost = buy_price_b + (Decimal("1") - sell_price_a)

            if total_cost < Decimal("1"):
                profit = Decimal("1") - total_cost
                profit_bps = float(profit * 10000)

                if profit_bps >= self.min_arbitrage_profit_bps:
                    liquidity = min(
                        comparison_a.liquidity or Decimal("0"),
                        comparison_b.liquidity or Decimal("0"),
                    )

                    return ArbitrageOpportunity(
                        market_a_id=market_b.id,
                        outcome_a_id=outcome_b_id,
                        market_b_id=market_a.id,
                        outcome_b_id=outcome_a_id,
                        buy_price=buy_price_b,
                        sell_price=sell_price_a,
                        profit_bps=profit_bps,
                        liquidity=liquidity,
                    )

        return None

    def _get_price_comparison(
        self, market_id: str, outcome_id: str
    ) -> Optional[PriceComparison]:
        """Get price comparison for a market/outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
        
        Returns:
            PriceComparison or None if not found.
        """
        with self.database.session() as session:
            # Get latest orderbook snapshot
            orderbook_repo = OrderbookSnapshotRepository(session)
            orderbook_snapshot = orderbook_repo.get_latest(market_id, outcome_id)

            if not orderbook_snapshot:
                # Try to get from outcome price
                outcome_repo = OutcomeRepository(session)
                outcome = outcome_repo.get(outcome_id)
                if outcome and outcome.price:
                    return PriceComparison(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        best_bid_price=None,
                        best_ask_price=None,
                        midpoint=outcome.price,
                        spread=None,
                        liquidity=None,
                        orderbook=None,
                    )
                return None

            # Convert to domain model
            from polytrader.core.models_polymarket import OrderbookSnapshot as OrderbookDomain

            orderbook = OrderbookDomain(
                id=orderbook_snapshot.id,
                market_id=orderbook_snapshot.market_id,
                outcome_id=orderbook_snapshot.outcome_id,
                timestamp=orderbook_snapshot.timestamp,
                best_bid_price=orderbook_snapshot.best_bid_price,
                best_bid_size=orderbook_snapshot.best_bid_size,
                best_ask_price=orderbook_snapshot.best_ask_price,
                best_ask_size=orderbook_snapshot.best_ask_size,
                midpoint=orderbook_snapshot.midpoint,
                spread=orderbook_snapshot.spread,
                bids=orderbook_snapshot.bids,
                asks=orderbook_snapshot.asks,
            )

            # Calculate liquidity
            liquidity = None
            if orderbook.best_bid_size and orderbook.best_ask_size:
                liquidity = orderbook.best_bid_size + orderbook.best_ask_size

            return PriceComparison(
                market_id=market_id,
                outcome_id=outcome_id,
                best_bid_price=orderbook.best_bid_price,
                best_ask_price=orderbook.best_ask_price,
                midpoint=orderbook.midpoint,
                spread=orderbook.spread,
                liquidity=liquidity,
                orderbook=orderbook,
            )

    def _find_comparable_markets(self, market: Market) -> list[Market]:
        """Find markets comparable to the given market.
        
        Args:
            market: Market to find comparables for.
        
        Returns:
            List of comparable markets.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)

            # Find markets with similar question/category
            # This is simplified - in practice would use semantic similarity
            comparable = []

            # Same category
            if market.category:
                from polytrader.data.storage.models import MarketModel
                from polytrader.core.models_polymarket import MarketStatus, MarketType
                
                db_markets = (
                    session.query(MarketModel)
                    .filter(
                        MarketModel.category == market.category,
                        MarketModel.id != market.id,
                        MarketModel.status == "open",
                    )
                    .limit(20)
                    .all()
                )

                for db_market in db_markets:
                    comparable.append(
                        Market(
                            id=db_market.id,
                            slug=db_market.slug,
                            question=db_market.question,
                            description=db_market.description,
                            category=db_market.category,
                            status=MarketStatus(db_market.status) if db_market.status else MarketStatus.OPEN,
                            market_type=MarketType(db_market.market_type) if db_market.market_type else None,
                            start_date=db_market.start_date,
                            end_date=db_market.end_date,
                            resolution_date=db_market.resolution_date,
                            resolved_outcome_id=db_market.resolved_outcome_id,
                            volume_total=db_market.volume_total,
                            volume_24h=db_market.volume_24h,
                            liquidity=db_market.liquidity,
                        )
                    )

            return comparable

    def _find_equivalent_outcome(
        self, market: Market, target_outcome_id: str, target_market: Market
    ) -> Optional[str]:
        """Find equivalent outcome in another market.
        
        Args:
            market: Market to search in.
            target_outcome_id: Target outcome ID.
            target_market: Target market.
        
        Returns:
            Equivalent outcome ID or None.
        """
        with self.database.session() as session:
            outcome_repo = OutcomeRepository(session)

            # Get target outcome name
            target_outcome = outcome_repo.get(target_outcome_id)
            if not target_outcome:
                return None

            target_name = target_outcome.name

            # Find outcome with same name in new market
            outcomes = outcome_repo.get_by_market(market.id)
            for outcome in outcomes:
                if outcome.name == target_name:
                    return outcome.id

            # For binary markets, YES/NO are equivalent across markets
            # This is simplified - in practice would use semantic matching
            if target_name in ["YES", "NO"]:
                for outcome in outcomes:
                    if outcome.name in ["YES", "NO"]:
                        return outcome.id

            return None
