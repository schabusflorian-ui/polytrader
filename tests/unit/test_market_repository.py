"""
Unit tests for MarketRepository slug/ID reconciliation and canonicalize behavior.

When the same slug exists with hex as markets.id and discovery sends numeric id,
the repo canonicalizes: updates the row to use numeric id and condition_id for hex.
"""

from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.data.storage.repositories.market_repository import MarketRepository


class TestIsHexMarketId:
    """Tests for _is_hex_market_id."""

    def test_returns_true_for_0x_prefix(self):
        assert MarketRepository._is_hex_market_id("0xabc") is True
        assert MarketRepository._is_hex_market_id("0xd2101444fd198889") is True

    def test_returns_false_for_numeric(self):
        assert MarketRepository._is_hex_market_id("1129962") is False
        assert MarketRepository._is_hex_market_id("123") is False

    def test_returns_false_for_empty(self):
        assert MarketRepository._is_hex_market_id("") is False

    def test_returns_false_for_slug(self):
        assert MarketRepository._is_hex_market_id("will-u2-perform") is False


def _make_market(
    id: str = "1129962",
    slug: str = "will-u2-perform-at-the-2026-todo-mundo-no-rio-music-festival",
) -> Market:
    return Market(
        id=id,
        slug=slug,
        question="Will U2 perform?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
    )


class TestGetOrCreateCanonicalize:
    """get_or_create calls _canonicalize_market_id_to_numeric when existing id is hex and new is numeric."""

    def test_canonicalize_called_when_existing_hex_new_numeric(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market_hex = MagicMock()
        db_market_hex.id = "0xd2101444fd198889a3dc8b1009fe38e334b03d51a79520240e09bbafbe513136"
        db_market_hex.slug = "will-u2-perform-at-the-2026-todo-mundo-no-rio-music-festival"
        canonical_market = MagicMock()
        canonical_market.id = "1129962"

        session.query.return_value.filter.return_value.first.side_effect = [
            None,  # get(market.id) -> None
            db_market_hex,  # get_by_slug -> existing row with hex id
        ]

        with patch.object(
            repo,
            "_canonicalize_market_id_to_numeric",
            return_value=canonical_market,
        ) as mock_canon:
            result = repo.get_or_create(_make_market())

        assert result is canonical_market
        mock_canon.assert_called_once()
        call_db, call_market = mock_canon.call_args[0]
        assert call_db.id.startswith("0x")
        assert call_market.id == "1129962"

    def test_no_canonicalize_when_existing_numeric_new_numeric(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market_existing = MagicMock()
        db_market_existing.id = "111"
        db_market_existing.slug = "same-slug"

        session.query.return_value.filter.return_value.first.side_effect = [
            None,
            db_market_existing,
        ]

        with patch.object(
            repo,
            "_canonicalize_market_id_to_numeric",
        ) as mock_canon:
            result = repo.get_or_create(_make_market(id="222", slug="same-slug"))

        mock_canon.assert_not_called()
        assert result is db_market_existing


class TestUpsertCanonicalize:
    """upsert calls _canonicalize_market_id_to_numeric when existing id is hex and new is numeric."""

    def test_canonicalize_called_when_existing_hex_new_numeric(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market_hex = MagicMock()
        db_market_hex.id = "0xd2101444fd198889a3dc8b1009fe38e334b03d51a79520240e09bbafbe513136"
        db_market_hex.slug = "will-u2-perform-at-the-2026-todo-mundo-no-rio-music-festival"
        canonical_market = MagicMock()
        canonical_market.id = "1129962"

        session.query.return_value.filter.return_value.first.side_effect = [
            None,  # get(market.id) -> None
            db_market_hex,  # get_by_slug
        ]

        with patch.object(
            repo,
            "_canonicalize_market_id_to_numeric",
            return_value=canonical_market,
        ) as mock_canon:
            result = repo.upsert(_make_market())

        assert result is canonical_market
        mock_canon.assert_called_once()
        call_db, call_market = mock_canon.call_args[0]
        assert call_db.id.startswith("0x")
        assert call_market.id == "1129962"

    def test_no_canonicalize_when_existing_numeric(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market_existing = MagicMock()
        db_market_existing.id = "111"
        db_market_existing.slug = "same-slug"

        session.query.return_value.filter.return_value.first.side_effect = [
            None,
            db_market_existing,
        ]

        with patch.object(
            repo,
            "_canonicalize_market_id_to_numeric",
        ) as mock_canon:
            result = repo.upsert(_make_market(id="222", slug="same-slug"))

        mock_canon.assert_not_called()
        assert result is db_market_existing
