"""
Unit tests for compliance checks.
"""

from datetime import datetime, timedelta, timezone

import pytest

from polytrader.safety.compliance_checks import ComplianceChecker
from polytrader.safety.config import SafetyConfig


class TestComplianceChecker:
    """Test ComplianceChecker class."""

    def test_market_with_open_status_allowed(self):
        """Test that market with 'open' status is allowed."""
        config = SafetyConfig()
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {"id": "YES", "price": 0.50},
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed

    def test_market_with_closed_status_rejected(self):
        """Test that market with 'closed' status is rejected."""
        config = SafetyConfig()
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "closed",
            "end_date": datetime.now(timezone.utc) - timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "status is 'closed'" in reason

    def test_market_already_closed_rejected(self):
        """Test that market past end_date is rejected."""
        config = SafetyConfig()
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) - timedelta(hours=1),  # Closed 1h ago
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "already closed" in reason

    def test_market_closing_soon_rejected(self):
        """Test that market closing within min_time_to_close is rejected."""
        config = SafetyConfig(min_time_to_close_hours=4.0)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(hours=2),  # Closes in 2h
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "closes in" in reason
        assert "2." in reason  # 2 hours

    def test_market_with_sufficient_time_allowed(self):
        """Test that market with sufficient time to close is allowed."""
        config = SafetyConfig(min_time_to_close_hours=4.0)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(hours=10),  # Closes in 10h
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed

    def test_market_with_no_end_date_allowed(self):
        """Test that market with no end_date (perpetual) is allowed."""
        config = SafetyConfig()
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": None,  # No end date
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed

    def test_market_liquidity_below_minimum_rejected(self):
        """Test that market with insufficient liquidity is rejected."""
        config = SafetyConfig(min_liquidity=1000.0)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 500.0,  # Below 1000 minimum
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "liquidity $500.00 below minimum $1000.00" in reason

    def test_market_liquidity_at_minimum_allowed(self):
        """Test that market with liquidity at minimum is allowed."""
        config = SafetyConfig(min_liquidity=1000.0)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 1000.0,  # Exactly at minimum
            "volume_24h": 1000.0,
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed

    def test_market_volume_below_minimum_rejected(self):
        """Test that market with insufficient 24h volume is rejected."""
        config = SafetyConfig(min_volume_24h=100.0)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 50.0,  # Below 100 minimum
            "outcomes": [{"id": "YES", "price": 0.50}],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "24h volume $50.00 below minimum $100.00" in reason

    def test_outcome_probability_too_low_rejected(self):
        """Test that outcome with probability below minimum is rejected."""
        config = SafetyConfig(min_probability=0.05)  # 5%
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {"id": "YES", "price": 0.02},  # 2% (below 5% minimum)
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "probability 2.0% outside allowed range" in reason

    def test_outcome_probability_too_high_rejected(self):
        """Test that outcome with probability above maximum is rejected."""
        config = SafetyConfig(max_probability=0.95)  # 95%
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {"id": "YES", "price": 0.98},  # 98% (above 95% maximum)
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "probability 98.0% outside allowed range" in reason

    def test_outcome_probability_in_range_allowed(self):
        """Test that outcome with probability in allowed range is allowed."""
        config = SafetyConfig(min_probability=0.05, max_probability=0.95)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {"id": "YES", "price": 0.50},  # 50% (in range)
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed

    def test_outcome_not_found_rejected(self):
        """Test that non-existent outcome is rejected."""
        config = SafetyConfig()
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {"id": "YES", "price": 0.50},
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "NO")  # NO doesn't exist

        assert not allowed
        assert "Outcome 'NO' not found" in reason

    def test_spread_within_limit_allowed(self):
        """Test that spread within limit is allowed."""
        config = SafetyConfig(max_spread_pct=0.05)  # 5%
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {
                    "id": "YES",
                    "price": 0.50,
                    "best_bid": 0.49,
                    "best_ask": 0.51,  # Spread: 4.1%
                },
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed

    def test_spread_exceeds_limit_rejected(self):
        """Test that spread exceeding limit is rejected."""
        config = SafetyConfig(max_spread_pct=0.05)  # 5%
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {
                    "id": "YES",
                    "price": 0.50,
                    "best_bid": 0.45,
                    "best_ask": 0.55,  # Spread: 22.2%
                },
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert not allowed
        assert "Spread" in reason
        assert "exceeds maximum" in reason

    def test_missing_orderbook_data_allowed(self):
        """Test that missing orderbook data (no spread check) is allowed."""
        config = SafetyConfig(max_spread_pct=0.05)
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=1),
            "liquidity": 5000.0,
            "volume_24h": 1000.0,
            "outcomes": [
                {
                    "id": "YES",
                    "price": 0.50,
                    # No best_bid/best_ask (spread check skipped)
                },
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed  # Spread check skipped when no orderbook

    def test_all_checks_pass_for_valid_market(self):
        """Test that valid market passes all checks."""
        config = SafetyConfig.production()
        checker = ComplianceChecker(config)

        market = {
            "id": "0x123",
            "status": "open",
            "end_date": datetime.now(timezone.utc) + timedelta(days=7),  # 7 days (well above 24h min)
            "liquidity": 5000.0,
            "volume_24h": 2000.0,  # Higher volume for production config
            "outcomes": [
                {
                    "id": "YES",
                    "price": 0.50,
                    "best_bid": 0.493,  # Tighter spread (1.4%) to pass 3% max
                    "best_ask": 0.507,
                },
            ],
        }

        allowed, reason = checker.check_market_eligibility(market, "YES")

        assert allowed, f"Expected market to be eligible, but got: {reason}"
        assert reason == "Market is eligible for trading"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
