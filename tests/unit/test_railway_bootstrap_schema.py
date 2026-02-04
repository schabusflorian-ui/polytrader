"""
Unit tests for Railway bootstrap schema.

Ensures the bootstrap SQL includes columns required by collection
(_get_active_markets uses volume_24h, slug, etc.). See docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md.
"""

import pytest
from pathlib import Path


BOOTSTRAP_PATH = Path(__file__).resolve().parents[2] / "deployment" / "railway" / "bootstrap-database.py"


@pytest.fixture
def bootstrap_sql():
    """Read BOOTSTRAP_SQL from bootstrap-database.py."""
    text = BOOTSTRAP_PATH.read_text()
    # Extract the triple-quoted string
    start = text.find('BOOTSTRAP_SQL = """')
    assert start >= 0, "BOOTSTRAP_SQL not found"
    start += len('BOOTSTRAP_SQL = """')
    end = text.find('"""', start)
    assert end >= 0, "End of BOOTSTRAP_SQL not found"
    return text[start:end]


def test_markets_table_has_volume_24h(bootstrap_sql):
    """Markets table must have volume_24h for _get_active_markets()."""
    assert "volume_24h NUMERIC(20,8)" in bootstrap_sql or "volume_24h NUMERIC" in bootstrap_sql


def test_markets_table_has_slug(bootstrap_sql):
    """Markets table must have slug (collection query selects m.slug)."""
    assert "slug VARCHAR(255)" in bootstrap_sql


def test_markets_table_has_volume_total(bootstrap_sql):
    """Markets table should have volume_total for alignment with migration 001."""
    assert "volume_total NUMERIC(20,8)" in bootstrap_sql or "volume_total NUMERIC" in bootstrap_sql


def test_markets_table_has_resolved_outcome_id(bootstrap_sql):
    """Markets table should have resolved_outcome_id for alignment with migration 001."""
    assert "resolved_outcome_id VARCHAR(255)" in bootstrap_sql


def test_markets_table_status_default_open(bootstrap_sql):
    """Markets status default should be 'open' to match collection WHERE m.status = 'open'."""
    assert "status VARCHAR(50) DEFAULT 'open'" in bootstrap_sql


def test_alter_table_adds_volume_24h_for_existing_dbs(bootstrap_sql):
    """Existing DBs must get volume_24h via ALTER TABLE ADD COLUMN IF NOT EXISTS."""
    assert "ALTER TABLE markets ADD COLUMN IF NOT EXISTS volume_24h" in bootstrap_sql


def test_alter_table_adds_slug_for_existing_dbs(bootstrap_sql):
    """Existing DBs must get slug via ALTER TABLE."""
    assert "ALTER TABLE markets ADD COLUMN IF NOT EXISTS slug" in bootstrap_sql


def test_outcomes_table_has_resolved_price_and_is_winning(bootstrap_sql):
    """Outcomes table should have resolved_price and is_winning for alignment with migration 001."""
    assert "resolved_price NUMERIC(5,4)" in bootstrap_sql or "resolved_price NUMERIC" in bootstrap_sql
    assert "is_winning BOOLEAN" in bootstrap_sql
