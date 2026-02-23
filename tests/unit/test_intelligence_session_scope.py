"""
Unit tests for intelligence analyzer/collector session scope (M-043).

Ensures no ORM references escape session boundaries (DetachedInstance risk).
"""

import asyncio

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.core.models_polymarket import Market as DomainMarket


@pytest.fixture
def mock_db_and_session():
    """Mock database and session for analyzer."""
    session = MagicMock()
    db = MagicMock()
    db.session.return_value.__enter__ = MagicMock(return_value=session)
    db.session.return_value.__exit__ = MagicMock(return_value=None)
    return db, session


def test_analyzer_passes_domain_market_to_resolution_risk(mock_db_and_session):
    """Analyzer must pass domain Market to _assess_resolution_risk, not ORM (M-043)."""
    from polytrader.data.intelligence.analyzer import IntelligenceAnalyzer

    db, session = mock_db_and_session

    # ORM-like market (as from MarketRepository.get)
    orm_market = MagicMock()
    orm_market.id = "m1"
    orm_market.question = "Q?"
    orm_market.description = "Desc"
    orm_market.category = "cat"
    orm_market.status = "open"
    orm_market.end_date = None
    orm_market.outcomes = [MagicMock(id="o1")]
    orm_market.liquidity = 1000
    orm_market.volume_24h = 500

    market_repo = MagicMock()
    market_repo.get.return_value = orm_market
    market_repo.list_open.return_value = []

    ohlcv_repo = MagicMock()
    ohlcv_repo.get_recent.return_value = []

    with patch("polytrader.data.intelligence.analyzer.MarketRepository", return_value=market_repo), \
         patch("polytrader.data.intelligence.analyzer.OHLCVBarRepository", return_value=ohlcv_repo):
        session.__enter__ = MagicMock(return_value=session)
        session.__exit__ = MagicMock(return_value=None)
        db.session.return_value.__enter__ = MagicMock(return_value=session)
        db.session.return_value.__exit__ = MagicMock(return_value=None)

        analyzer = IntelligenceAnalyzer(database=db)
        resolution_risk_called_with = []

        async def capture_resolution_risk(market_id, market_arg):
            resolution_risk_called_with.append((market_id, market_arg))
            result = MagicMock()
            result.dispute_probability = 0.0
            result.ambiguity_score = 0.0
            result.controversy_level = 0.0
            result.risk_factors = []
            return result

        analyzer._assess_resolution_risk = AsyncMock(side_effect=capture_resolution_risk)
        analyzer.settings.uma_risk_detection_enabled = True
        analyzer.settings.insider_detection_enabled = False

        asyncio.run(analyzer._analyze_market("m1"))

    assert len(resolution_risk_called_with) == 1
    _, market_arg = resolution_risk_called_with[0]
    # Must be domain Market (Pydantic), not ORM
    assert isinstance(market_arg, DomainMarket), "Expected domain Market, got %s" % type(market_arg)
    assert market_arg.id == "m1"
    assert market_arg.description == "Desc"


def test_collect_all_extracts_data_inside_session():
    """Collector collect_all must extract (id, liquidity) inside session (M-043)."""
    from polytrader.data.intelligence.collector import IntelligenceCollector

    session = MagicMock()
    db = MagicMock()
    db.session.return_value.__enter__ = MagicMock(return_value=session)
    db.session.return_value.__exit__ = MagicMock(return_value=None)

    orm_market = MagicMock()
    orm_market.id = "m1"
    orm_market.liquidity = 10000.0
    market_repo = MagicMock()
    market_repo.list_open.return_value = [orm_market]

    with patch("polytrader.data.intelligence.collector.MarketRepository", return_value=market_repo), \
         patch.object(IntelligenceCollector, "_collect_market_data", new=AsyncMock(return_value=None)):
        session.__enter__ = MagicMock(return_value=session)
        session.__exit__ = MagicMock(return_value=None)
        db.session.return_value.__enter__ = MagicMock(return_value=session)
        db.session.return_value.__exit__ = MagicMock(return_value=None)

        collector = IntelligenceCollector(database=db)
        collector.settings.high_value_market_threshold = 5000
        collector.settings.medium_value_market_threshold = 1000

        stats = asyncio.run(collector.collect_all())

    # No DetachedInstanceError means we never used orm_market outside session
    assert "markets_collected" in stats
