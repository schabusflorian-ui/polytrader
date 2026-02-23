"""
Unit tests for MarketRepository slug/ID reconciliation and canonicalize behavior.

When the same slug exists with hex as markets.id and discovery sends numeric id,
the repo canonicalizes: updates the row to use numeric id and condition_id for hex.

Also tests alias resolution: get(alias_id) returns the same market as get(canonical_id),
and upsert/get_or_create add aliases when reconciling by slug.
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

        # get(market.id) does: PK .first(), then alias .first(); get_by_slug does one .first()
        def first_returns():
            yield None  # get: PK lookup
            yield None  # get: alias lookup
            yield db_market_hex  # get_by_slug
            while True:
                yield None

        gen = first_returns()
        session.query.return_value.filter.return_value.first.side_effect = lambda: next(gen)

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

        def first_returns():
            yield None
            yield None
            yield db_market_existing
            while True:
                yield None

        gen = first_returns()
        session.query.return_value.filter.return_value.first.side_effect = lambda: next(gen)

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

        def first_returns():
            yield None
            yield None
            yield db_market_hex
            while True:
                yield None

        gen = first_returns()
        session.query.return_value.filter.return_value.first.side_effect = lambda: next(gen)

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

        def first_returns():
            yield None
            yield None
            yield db_market_existing
            while True:
                yield None

        gen = first_returns()
        session.query.return_value.filter.return_value.first.side_effect = lambda: next(gen)

        with patch.object(
            repo,
            "_canonicalize_market_id_to_numeric",
        ) as mock_canon:
            result = repo.upsert(_make_market(id="222", slug="same-slug"))

        mock_canon.assert_not_called()
        assert result is db_market_existing


class TestResolveToDbMarketId:
    """Tests for resolve_to_db_market_id (wire id -> numeric DB market_id for FK writes)."""

    def test_returns_none_for_empty(self):
        session = MagicMock()
        repo = MarketRepository(session)
        assert repo.resolve_to_db_market_id("") is None
        assert repo.resolve_to_db_market_id("   ") is None

    def test_returns_none_when_condition_id_not_found(self):
        session = MagicMock()
        repo = MarketRepository(session)
        # get(0x): PK lookup -> None, alias lookup -> None, condition_id lookup -> None
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = None
        q2 = MagicMock()
        q2.filter.return_value.first.return_value = None
        q3 = MagicMock()
        q3.filter.return_value.first.return_value = None
        session.query.side_effect = [q1, q2, q3]
        assert repo.resolve_to_db_market_id("0xabc") is None

    def test_returns_none_when_condition_id_found_but_row_id_still_hex(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market_hex = MagicMock()
        db_market_hex.id = "0xd2101444fd198889a3dc8b1009fe38e334b03d51a79520240e09bbafbe513136"
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = None
        q2 = MagicMock()
        q2.filter.return_value.first.return_value = None
        q3 = MagicMock()
        q3.filter.return_value.first.return_value = db_market_hex
        session.query.side_effect = [q1, q2, q3]
        assert repo.resolve_to_db_market_id("0xd2101444fd198889") is None

    def test_returns_numeric_id_when_condition_id_resolves_to_canonical_row(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market = MagicMock()
        db_market.id = "1129962"
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = None
        q2 = MagicMock()
        q2.filter.return_value.first.return_value = None
        q3 = MagicMock()
        q3.filter.return_value.first.return_value = db_market
        session.query.side_effect = [q1, q2, q3]
        result = repo.resolve_to_db_market_id("0xd2101444fd198889a3dc8b1009fe38e334b03d51a79520240e09bbafbe513136")
        assert result == "1129962"

    def test_returns_numeric_id_for_numeric_when_found(self):
        session = MagicMock()
        repo = MarketRepository(session)
        market = MagicMock()
        market.id = "1129962"
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = market
        session.query.side_effect = [q1]
        result = repo.resolve_to_db_market_id("1129962")
        assert result == "1129962"

    def test_returns_none_for_numeric_when_not_found(self):
        session = MagicMock()
        repo = MarketRepository(session)
        # get("999999"): PK lookup -> None, then alias lookup (no 0x branch)
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = None
        q2 = MagicMock()
        q2.filter.return_value.first.return_value = None
        session.query.side_effect = [q1, q2]
        assert repo.resolve_to_db_market_id("999999") is None


class TestGetResolvesAlias:
    """get(market_id) resolves via market_aliases when PK miss."""

    def test_get_by_alias_returns_canonical_market(self):
        session = MagicMock()
        repo = MarketRepository(session)
        canonical_market = MagicMock()
        canonical_market.id = "111"
        alias_row = MagicMock()
        alias_row.canonical_market_id = "111"

        # get("222"): PK lookup -> None, alias lookup -> alias_row, then query by 111 -> canonical_market
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = None
        q2 = MagicMock()
        q2.filter.return_value.first.return_value = alias_row
        q3 = MagicMock()
        q3.filter.return_value.first.return_value = canonical_market
        session.query.side_effect = [q1, q2, q3]

        result = repo.get("222")
        assert result is canonical_market
        assert result.id == "111"

    def test_get_by_pk_returns_directly(self):
        session = MagicMock()
        repo = MarketRepository(session)
        market = MagicMock()
        market.id = "111"
        q1 = MagicMock()
        q1.filter.return_value.first.return_value = market
        session.query.side_effect = [q1]

        result = repo.get("111")
        assert result is market


class TestUpsertAddsAlias:
    """upsert calls _add_alias when reconciling by slug with different id."""

    def test_upsert_adds_alias_when_slug_match_different_id(self):
        session = MagicMock()
        repo = MarketRepository(session)
        db_market_existing = MagicMock()
        db_market_existing.id = "111"
        db_market_existing.slug = "same-slug"

        session.query.return_value.filter.return_value.first.side_effect = [
            None,  # get("222"): PK lookup
            None,  # get("222"): alias lookup
            db_market_existing,  # get_by_slug
        ]
        session.execute = MagicMock()

        with patch.object(repo, "_update_market_fields", return_value=db_market_existing):
            result = repo.upsert(_make_market(id="222", slug="same-slug"))

        assert result is db_market_existing
        session.execute.assert_called()
        call_args = session.execute.call_args
        assert call_args is not None
        # Second element is the params dict for _add_alias (canonical, alias, atype)
        params = call_args[0][1] if isinstance(call_args[0][1], dict) else call_args[1]
        assert params.get("canonical") == "111" and params.get("alias") == "222"
