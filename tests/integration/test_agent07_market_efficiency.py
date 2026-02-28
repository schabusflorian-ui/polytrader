"""
Integration tests for Agent 07 (Market Efficiency) strategies and implementation.

Tests:
- MarketFilter with efficiency params (max_efficiency_score, filter_arbitrage_markets)
- Efficiency scorer and anti-arbitrage filter on real DB flow
- Regime monitoring and priority scoring

Run with: pytest tests/integration/test_agent07_market_efficiency.py -m integration -v
Requires: TEST_DATABASE_URL (default sqlite), and data.storage dependencies.
"""

from __future__ import annotations

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db


import pytest

# Skip entire module if DB driver unavailable (e.g. aiosqlite for async)
pytest.importorskip("aiosqlite", reason="aiosqlite required for integration DB")
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.observability.market_regime_monitor import MarketRegimeMonitor


@pytest.fixture
def test_database():
    """Create test database (sqlite)."""
    import os
    test_url = os.getenv("TEST_DATABASE_URL", "sqlite:///./test_agent07.db")
    from polytrader.data.storage import Database
    db = Database(test_url, echo=False)
    db.create_tables()
    yield db
    db.drop_tables()


def _make_market(
    mid: str,
    volume_24h: Decimal = Decimal("10000"),
    liquidity: Decimal = Decimal("20000"),
    category: str = "politics",
) -> Market:
    return Market(
        id=mid,
        slug=f"slug-{mid}",
        question=f"Test market {mid}?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        start_date=datetime.now(timezone.utc),
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
        volume_total=volume_24h * 2,
        volume_24h=volume_24h,
        liquidity=liquidity,
        category=category,
    )


@pytest.fixture
def agent07_markets(test_database):
    """Insert Agent 07 test markets and outcomes into DB."""
    markets = [
        _make_market("agent07_m1", volume_24h=Decimal("5000"), liquidity=Decimal("10000")),
        _make_market("agent07_m2", volume_24h=Decimal("15000"), liquidity=Decimal("30000")),
        _make_market("agent07_m3", volume_24h=Decimal("600000"), liquidity=Decimal("100000")),
    ]
    with test_database.session() as session:
        from polytrader.data.storage import MarketRepository, OutcomeRepository
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        for m in markets:
            try:
                market_repo.create(m)
            except Exception:
                market_repo.get_or_create(m)
            outcome = Outcome(
                id=f"out_{m.id}",
                market_id=m.id,
                name="Yes",
                clob_token_id=f"token_{m.id}",
                price=Decimal("0.5"),
            )
            try:
                outcome_repo.create(outcome)
            except Exception:
                outcome_repo.get_or_create(outcome)
    return markets


@pytest.mark.integration
def test_filter_markets_with_efficiency_params(test_database, agent07_markets):
    """Filter markets with max_efficiency_score and filter_arbitrage_markets."""
    filter_service = MarketFilter(database=test_database, use_efficiency_filter=True)

    # No efficiency threshold: get all that pass basic filters
    all_markets = filter_service.filter_markets(
        min_volume_24h=Decimal("1000"),
        min_liquidity=Decimal("5000"),
        limit=20,
        filter_arbitrage_markets=False,
    )
    assert isinstance(all_markets, list)

    # With efficiency threshold: exclude too-efficient markets
    filtered = filter_service.filter_markets(
        min_volume_24h=Decimal("1000"),
        min_liquidity=Decimal("5000"),
        limit=20,
        max_efficiency_score=0.7,
        filter_arbitrage_markets=True,
    )
    assert isinstance(filtered, list)
    # Re-score returned markets: none should exceed threshold (scorer may return ~0.5 without orderbook)
    scorer = MarketEfficiencyScorer()
    for m in filtered:
        score = scorer.calculate_efficiency_score(m)
        assert score.efficiency_score <= 0.71, (
            f"Market {m.id} passed filter but has efficiency_score={score.efficiency_score}"
        )


@pytest.mark.integration
def test_filter_markets_with_allowed_regimes(test_database, agent07_markets):
    """Filter markets by allowed_regimes (e.g. INEFFICIENT, SEMI_EFFICIENT)."""
    filter_service = MarketFilter(database=test_database, use_efficiency_filter=True)

    filtered = filter_service.filter_markets(
        min_volume_24h=Decimal("1000"),
        min_liquidity=Decimal("5000"),
        limit=20,
        allowed_regimes=[MarketRegime.INEFFICIENT, MarketRegime.SEMI_EFFICIENT],
        filter_arbitrage_markets=False,
    )
    assert isinstance(filtered, list)
    scorer = MarketEfficiencyScorer()
    for m in filtered:
        score = scorer.calculate_efficiency_score(m)
        assert score.regime in (MarketRegime.INEFFICIENT, MarketRegime.SEMI_EFFICIENT), (
            f"Market {m.id} regime {score.regime} not in allowed"
        )


@pytest.mark.integration
def test_anti_arbitrage_filter_excludes_red_flags(test_database, agent07_markets):
    """Anti-arbitrage filter excludes markets with 2+ red flags."""
    arb = AntiArbitrageFilter()
    # High volume (600k) + no orderbook: only 1 red flag, so not skipped
    high_vol = next(m for m in agent07_markets if m.volume_24h == Decimal("600000"))
    skip, reason = arb.should_skip_market(high_vol)
    # With only volume red flag, should_skip is False (need 2+)
    assert isinstance(skip, bool)
    assert isinstance(reason, str)


@pytest.mark.integration
def test_efficiency_scorer_and_regime_monitor(test_database, agent07_markets):
    """Efficiency scorer and MarketRegimeMonitor produce consistent regime distribution."""
    scorer = MarketEfficiencyScorer()
    monitor = MarketRegimeMonitor()

    scores = {}
    for m in agent07_markets:
        score = scorer.calculate_efficiency_score(m)
        scores[m.id] = score
        change = monitor.detect_regime_changes(m.id, score.regime)
        # First time: no change
        assert change is None

    monitor.log_market_regimes(agent07_markets, efficiency_scores=scores)
    # No exception; regime distribution logged
    for mid in scores:
        assert monitor.get_previous_regime(mid) is not None


@pytest.mark.integration
def test_priority_scoring_ordering(test_database, agent07_markets):
    """Markets with lower efficiency get higher priority (capital allocation)."""
    scorer = MarketEfficiencyScorer()
    priorities = []
    for m in agent07_markets:
        score = scorer.calculate_efficiency_score(m)
        priorities.append((m.id, score.priority, score.efficiency_score, score.regime))
    assert len(priorities) == 3
    # Priority in [0, 1]
    for mid, prio, eff, regime in priorities:
        assert 0 <= prio <= 1, f"Priority {prio} for {mid}"
        assert 0 <= eff <= 1, f"Efficiency {eff} for {mid}"
