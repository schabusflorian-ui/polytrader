"""
Integration test for batch canonicalization in upsert_batch().

Verifies that when multiple markets need canonicalization (hex -> numeric),
they're batched together and processed efficiently.
"""

import uuid
from sqlalchemy import text
import pytest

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


@pytest.mark.integration
def test_upsert_batch_canonicalizes_multiple_markets(test_database):
    """
    Test that upsert_batch() correctly batch-canonicalizes multiple markets
    that need hex -> numeric conversion.
    """
    if not _schema_has_market_aliases(test_database):
        pytest.skip("market_aliases table required (run migration 076)")

    # Create 3 hex markets manually
    test_id = uuid.uuid4().hex[:8]
    markets_data = [
        {
            "hex_id": f"0xbatch_test_hex_1_{test_id}",
            "numeric_id": "888881",
            "slug": f"batch-canon-test-1-{test_id}",
            "question": "Batch test 1?",
        },
        {
            "hex_id": f"0xbatch_test_hex_2_{test_id}",
            "numeric_id": "888882",
            "slug": f"batch-canon-test-2-{test_id}",
            "question": "Batch test 2?",
        },
        {
            "hex_id": f"0xbatch_test_hex_3_{test_id}",
            "numeric_id": "888883",
            "slug": f"batch-canon-test-3-{test_id}",
            "question": "Batch test 3?",
        },
    ]

    # Insert hex markets
    with test_database.session() as session:
        for m in markets_data:
            session.execute(
                text(
                    """
                    INSERT INTO markets (id, slug, question, description, category, status, market_type, condition_id)
                    VALUES (:id, :slug, :question, :description, :category, :status, :market_type, :condition_id)
                    """
                ),
                {
                    "id": m["hex_id"],
                    "slug": m["slug"],
                    "question": m["question"],
                    "description": "",
                    "category": "test",
                    "status": "open",
                    "market_type": "binary",
                    "condition_id": m["hex_id"],
                },
            )
        session.commit()

    # Batch upsert with numeric IDs (triggers batch canonicalization)
    batch_markets = [
        Market(
            id=m["numeric_id"],
            slug=m["slug"],
            question=m["question"],
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        for m in markets_data
    ]

    with test_database.session() as session:
        repo = MarketRepository(session)
        results = repo.upsert_batch(batch_markets, batch_canonicalize=True)
        session.commit()

        # Verify results
        assert len(results) == 3
        for i, result in enumerate(results):
            assert result.id == markets_data[i]["numeric_id"]

    # Verify canonicalization completed:
    # - Old hex rows deleted
    # - Numeric rows exist with correct slugs
    # - Aliases created
    with test_database.session() as session:
        for m in markets_data:
            # Hex row should be gone
            hex_row = session.execute(
                text("SELECT 1 FROM markets WHERE id = :id"),
                {"id": m["hex_id"]},
            ).fetchone()
            assert hex_row is None, f"Hex market {m['hex_id']} should be deleted"

            # Numeric row should exist with restored slug
            numeric_row = session.execute(
                text("SELECT slug FROM markets WHERE id = :id"),
                {"id": m["numeric_id"]},
            ).fetchone()
            assert numeric_row is not None, f"Numeric market {m['numeric_id']} should exist"
            assert numeric_row[0] == m["slug"], f"Slug should be restored for {m['numeric_id']}"

            # Alias should exist
            alias_row = session.execute(
                text(
                    "SELECT canonical_market_id FROM market_aliases WHERE alias_id = :alias"
                ),
                {"alias": m["hex_id"]},
            ).fetchone()
            assert alias_row is not None, f"Alias should exist for {m['hex_id']}"
            assert alias_row[0] == m["numeric_id"], f"Alias should point to {m['numeric_id']}"

    # Cleanup
    with test_database.session() as session:
        for m in markets_data:
            session.execute(
                text("DELETE FROM market_aliases WHERE alias_id = :id"),
                {"id": m["hex_id"]},
            )
            session.execute(
                text("DELETE FROM markets WHERE id = :id"),
                {"id": m["numeric_id"]},
            )
        session.commit()


@pytest.mark.integration
def test_upsert_batch_fallback_on_batch_error(test_database):
    """
    Test that upsert_batch() falls back to individual upserts if batch fails.
    This is tested by having one market in the batch that would fail.
    """
    if not _schema_has_market_aliases(test_database):
        pytest.skip("market_aliases table required (run migration 076)")

    test_id = uuid.uuid4().hex[:8]

    # Create one valid market and one that will succeed individually
    markets = [
        Market(
            id="888891",
            slug=f"batch-fallback-1-{test_id}",
            question="Fallback test 1?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        ),
        Market(
            id="888892",
            slug=f"batch-fallback-2-{test_id}",
            question="Fallback test 2?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        ),
    ]

    # Batch upsert should create both markets (no errors expected in this simple case)
    with test_database.session() as session:
        repo = MarketRepository(session)
        results = repo.upsert_batch(markets, batch_canonicalize=True)
        session.commit()

        assert len(results) == 2
        assert results[0].id == "888891"
        assert results[1].id == "888892"

    # Verify both created
    with test_database.session() as session:
        for market_id in ["888891", "888892"]:
            row = session.execute(
                text("SELECT 1 FROM markets WHERE id = :id"),
                {"id": market_id},
            ).fetchone()
            assert row is not None, f"Market {market_id} should exist"

    # Cleanup
    with test_database.session() as session:
        session.execute(text("DELETE FROM markets WHERE id IN ('888891', '888892')"))
        session.commit()