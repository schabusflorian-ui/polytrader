"""
Integration test: canonicalize market ID with existing child rows (outcomes).

Runs the real _canonicalize_market_id_to_numeric (INSERT new row → UPDATE children
→ DELETE old) against a database that has a market with hex id and an outcome row.
Asserts no FK violation and that the outcome points to the new market id after canonicalize.

Requires PostgreSQL with migrations applied (at least 001, 076 for market_aliases).
"""

import uuid

import pytest

from sqlalchemy import text

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.data.storage import MarketRepository
from tests.integration.conftest import requires_postgres_compatible_db


pytestmark = requires_postgres_compatible_db


def _schema_has_market_aliases(db):
    """Return True if market_aliases table exists (migration 076)."""
    try:
        with db.session() as session:
            session.execute(text("SELECT 1 FROM market_aliases LIMIT 0"))
        return True
    except Exception:
        return False


@pytest.fixture
def canonicalize_test_slug():
    """Unique slug so tests do not collide."""
    return f"canonicalize-integration-{uuid.uuid4().hex[:12]}"


@pytest.fixture
def hex_market_id():
    return "0xcanonicalize_test_hex_" + uuid.uuid4().hex[:8]


@pytest.fixture
def numeric_market_id():
    return "999999"


@pytest.mark.integration
def test_canonicalize_with_child_outcome_no_fk_violation(
    test_database,
    canonicalize_test_slug,
    hex_market_id,
    numeric_market_id,
):
    """
    With a market row (hex id) and an outcome row pointing to it, upsert with same slug
    and numeric id triggers canonicalize. Asserts no exception and outcome points to new id.
    """
    if not _schema_has_market_aliases(test_database):
        pytest.skip("market_aliases table required (run migration 076)")
    outcome_id = "out_canon_" + uuid.uuid4().hex[:8]
    with test_database.session() as session:
        # Insert market with hex id (bypass repo validation)
        session.execute(
            text(
                """
                INSERT INTO markets (id, slug, question, description, category, status, market_type, condition_id)
                VALUES (:id, :slug, :question, :description, :category, :status, :market_type, :condition_id)
                """
            ),
            {
                "id": hex_market_id,
                "slug": canonicalize_test_slug,
                "question": "Canonicalize test?",
                "description": "",
                "category": "test",
                "status": "open",
                "market_type": "binary",
                "condition_id": hex_market_id,
            },
        )
        # Insert outcome pointing to that market
        session.execute(
            text(
                """
                INSERT INTO outcomes (id, market_id, name, clob_token_id, price)
                VALUES (:id, :market_id, :name, :clob_token_id, :price)
                """
            ),
            {
                "id": outcome_id,
                "market_id": hex_market_id,
                "name": "YES",
                "clob_token_id": "0xoutcome_token",
                "price": 0.5,
            },
        )
        session.commit()

    # Trigger canonicalize: upsert same slug with numeric id
    with test_database.session() as session:
        repo = MarketRepository(session)
        market = Market(
            id=numeric_market_id,
            slug=canonicalize_test_slug,
            question="Canonicalize test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        result = repo.upsert(market)
        session.commit()
        assert result is not None
        assert result.id == numeric_market_id

    # Assert: outcome row now points to numeric id; old market row gone
    with test_database.session() as session:
        outcome_row = session.execute(
            text("SELECT market_id FROM outcomes WHERE id = :id"),
            {"id": outcome_id},
        ).fetchone()
        assert outcome_row is not None
        assert outcome_row[0] == numeric_market_id

        old_market = session.execute(
            text("SELECT 1 FROM markets WHERE id = :id"),
            {"id": hex_market_id},
        ).fetchone()
        assert old_market is None

        new_market = session.execute(
            text("SELECT 1 FROM markets WHERE id = :id"),
            {"id": numeric_market_id},
        ).fetchone()
        assert new_market is not None

    # Cleanup
    with test_database.session() as session:
        session.execute(text("DELETE FROM outcomes WHERE id = :id"), {"id": outcome_id})
        session.execute(text("DELETE FROM markets WHERE id = :id"), {"id": numeric_market_id})
        session.commit()
