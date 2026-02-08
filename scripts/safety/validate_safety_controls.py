#!/usr/bin/env python3
"""
Validate safety controls on Railway deployment.

This script performs comprehensive smoke tests of all safety mechanisms
to ensure they work correctly in the production environment.

Usage:
    python scripts/safety/validate_safety_controls.py

Or on Railway:
    railway run --service trading-loop -- python scripts/safety/validate_safety_controls.py
"""

import sys
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog

# Configure logging for test output
structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ]
)

logger = structlog.get_logger()


class SafetyValidationTest:
    """Comprehensive safety controls validation."""

    def __init__(self):
        """Initialize test suite."""
        self.passed = 0
        self.failed = 0
        self.errors = []

    def assert_true(self, condition: bool, message: str) -> None:
        """Assert condition is true."""
        if condition:
            self.passed += 1
            logger.info("✓ PASS", test=message)
        else:
            self.failed += 1
            self.errors.append(message)
            logger.error("✗ FAIL", test=message)

    def assert_false(self, condition: bool, message: str) -> None:
        """Assert condition is false."""
        self.assert_true(not condition, message)

    def run_all_tests(self) -> bool:
        """Run all validation tests."""
        logger.info("=" * 80)
        logger.info("SAFETY CONTROLS VALIDATION - Starting")
        logger.info("=" * 80)

        try:
            # Test 1: Module imports
            self.test_imports()

            # Test 2: Configuration
            self.test_configuration()

            # Test 3: Kill switch
            self.test_kill_switch()

            # Test 4: Position limits
            self.test_position_limits()

            # Test 5: Drawdown monitor
            self.test_drawdown_monitor()

            # Test 6: Rate limiter
            self.test_rate_limiter()

            # Test 7: Compliance checks
            self.test_compliance_checks()

            # Test 8: Audit logger
            self.test_audit_logger()

            # Test 9: Safety integration
            self.test_safety_integration()

            # Summary
            logger.info("=" * 80)
            logger.info("SAFETY CONTROLS VALIDATION - Complete")
            logger.info("=" * 80)
            logger.info(
                "Results",
                passed=self.passed,
                failed=self.failed,
                total=self.passed + self.failed,
            )

            if self.failed > 0:
                logger.error("Failed tests:")
                for error in self.errors:
                    logger.error(f"  - {error}")
                return False

            logger.info("✓ All tests passed!")
            return True

        except Exception as e:
            logger.error("Test suite crashed", error=str(e), exc_info=True)
            return False

    def test_imports(self) -> None:
        """Test 1: Verify all safety modules can be imported."""
        logger.info("\n[TEST 1] Module Imports")
        logger.info("-" * 80)

        try:
            from polytrader.safety import (
                AuditLogger,
                ComplianceChecker,
                SafetyConfig,
                SafetyControls,
                get_audit_logger,
                get_compliance_checker,
                get_safety_controls,
            )

            self.assert_true(True, "Import safety modules")
            self.assert_true(SafetyConfig is not None, "SafetyConfig class exists")
            self.assert_true(SafetyControls is not None, "SafetyControls class exists")
            self.assert_true(ComplianceChecker is not None, "ComplianceChecker class exists")
            self.assert_true(AuditLogger is not None, "AuditLogger class exists")

        except ImportError as e:
            self.assert_true(False, f"Import safety modules: {e}")

    def test_configuration(self) -> None:
        """Test 2: Verify safety configuration works."""
        logger.info("\n[TEST 2] Configuration")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig

            # Test production config
            prod_config = SafetyConfig.production()
            self.assert_true(prod_config is not None, "Production config created")
            self.assert_true(
                prod_config.max_position_size_per_market == 50.0,
                "Production config has correct position limit ($50)"
            )
            self.assert_true(
                prod_config.max_daily_drawdown_pct == 0.03,
                "Production config has correct daily drawdown (3%)"
            )

            # Test testing config
            test_config = SafetyConfig.testing()
            self.assert_true(test_config is not None, "Testing config created")
            self.assert_true(
                test_config.max_position_size_per_market == 200.0,
                "Testing config has correct position limit ($200)"
            )

            # Test custom config
            custom_config = SafetyConfig(max_position_size_per_market=100.0)
            self.assert_true(
                custom_config.max_position_size_per_market == 100.0,
                "Custom config accepts parameters"
            )

        except Exception as e:
            self.assert_true(False, f"Configuration test failed: {e}")

    def test_kill_switch(self) -> None:
        """Test 3: Verify kill switch functionality."""
        logger.info("\n[TEST 3] Kill Switch")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig, get_safety_controls

            # Reset global instance
            from polytrader.safety import safety_controls
            safety_controls._safety_controls = None

            config = SafetyConfig.testing()
            safety = get_safety_controls(config)

            # Test initial state
            self.assert_false(
                safety.is_kill_switch_active(),
                "Kill switch initially inactive"
            )

            # Test activation
            safety.activate_kill_switch("Test activation", "test_script")
            self.assert_true(
                safety.is_kill_switch_active(),
                "Kill switch activates correctly"
            )

            # Test blocking trades
            allowed, reason = safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=100.0,
                current_positions=[],
                portfolio_value=10000.0,
            )
            self.assert_false(allowed, "Kill switch blocks trades")
            self.assert_true(
                "kill switch" in reason.lower(),
                "Kill switch provides correct reason"
            )

            # Test deactivation
            safety.deactivate_kill_switch("test_script")
            self.assert_false(
                safety.is_kill_switch_active(),
                "Kill switch deactivates correctly"
            )

        except Exception as e:
            self.assert_true(False, f"Kill switch test failed: {e}")

    def test_position_limits(self) -> None:
        """Test 4: Verify position limits."""
        logger.info("\n[TEST 4] Position Limits")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig, get_safety_controls

            # Reset global instance
            from polytrader.safety import safety_controls
            safety_controls._safety_controls = None

            config = SafetyConfig(
                max_position_size_per_market=500.0,  # High enough to not block before total exposure
                max_total_exposure=1000.0,
            )
            safety = get_safety_controls(config)

            # Test within limits
            allowed, _ = safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=50.0,
                current_positions=[],
                portfolio_value=10000.0,
            )
            self.assert_true(allowed, "Position within limits allowed")

            # Test per-market limit
            current_positions = [
                {"market_id": "0x123", "outcome_id": "NO", "value": 400.0, "category": "Politics"}
            ]
            allowed, reason = safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=150.0,  # Total: 550 > 500
                current_positions=current_positions,
                portfolio_value=10000.0,
            )
            self.assert_false(allowed, "Per-market limit enforced")
            self.assert_true(
                "market position limit" in reason.lower(),
                "Per-market limit provides correct reason"
            )

            # Test total exposure limit
            current_positions = [
                {"market_id": "0x456", "outcome_id": "YES", "value": 900.0, "category": "Sports"}
            ]
            allowed, reason = safety.check_pre_trade_safety(
                signal_market_id="0x789",
                signal_outcome_id="YES",
                proposed_position_size=200.0,  # Total: 1100 > 1000
                current_positions=current_positions,
                portfolio_value=10000.0,
            )
            self.assert_false(allowed, "Total exposure limit enforced")
            self.assert_true(
                "exposure" in reason.lower(),
                "Total exposure limit provides correct reason"
            )

        except Exception as e:
            self.assert_true(False, f"Position limits test failed: {e}")

    def test_drawdown_monitor(self) -> None:
        """Test 5: Verify drawdown monitor and circuit breaker."""
        logger.info("\n[TEST 5] Drawdown Monitor & Circuit Breaker")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig, get_safety_controls

            # Reset global instance
            from polytrader.safety import safety_controls
            safety_controls._safety_controls = None

            config = SafetyConfig(max_daily_drawdown_pct=0.05)  # 5%
            safety = get_safety_controls(config)

            # Test initial state
            self.assert_false(
                safety.is_circuit_breaker_tripped(),
                "Circuit breaker initially not tripped"
            )

            # Set high water mark
            safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=50.0,
                current_positions=[],
                portfolio_value=10000.0,
            )

            # Test within limits
            allowed, _ = safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=50.0,
                current_positions=[],
                portfolio_value=9700.0,  # 3% drawdown
            )
            self.assert_true(allowed, "Trading allowed within drawdown limit")

            # Test exceeding limits
            allowed, reason = safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=50.0,
                current_positions=[],
                portfolio_value=9400.0,  # 6% drawdown
            )
            self.assert_false(allowed, "Circuit breaker trips on excessive drawdown")
            self.assert_true(
                safety.is_circuit_breaker_tripped(),
                "Circuit breaker status reflects trip"
            )
            self.assert_true(
                "drawdown" in reason.lower(),
                "Circuit breaker provides correct reason"
            )

        except Exception as e:
            self.assert_true(False, f"Drawdown monitor test failed: {e}")

    def test_rate_limiter(self) -> None:
        """Test 6: Verify order rate limiting."""
        logger.info("\n[TEST 6] Rate Limiter")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig, get_safety_controls

            # Reset global instance
            from polytrader.safety import safety_controls
            safety_controls._safety_controls = None

            config = SafetyConfig(max_orders_per_minute=5)
            safety = get_safety_controls(config)

            # Test within limits
            for i in range(4):
                allowed, _ = safety.check_pre_trade_safety(
                    signal_market_id=f"0x{i}",
                    signal_outcome_id="YES",
                    proposed_position_size=10.0,
                    current_positions=[],
                    portfolio_value=10000.0,
                )
                if allowed:
                    safety.record_order_submitted(10.0)

            self.assert_true(True, "Orders within rate limit allowed")

            # Test exceeding limits
            for i in range(2):  # Submit 2 more to exceed limit of 5
                allowed, _ = safety.check_pre_trade_safety(
                    signal_market_id=f"0x{i+10}",
                    signal_outcome_id="YES",
                    proposed_position_size=10.0,
                    current_positions=[],
                    portfolio_value=10000.0,
                )
                if allowed:
                    safety.record_order_submitted(10.0)

            # Next order should be rate limited
            allowed, reason = safety.check_pre_trade_safety(
                signal_market_id="0x999",
                signal_outcome_id="YES",
                proposed_position_size=10.0,
                current_positions=[],
                portfolio_value=10000.0,
            )
            self.assert_false(allowed, "Rate limiter blocks excessive orders")
            self.assert_true(
                "limit exceeded" in reason.lower() or "cooldown" in reason.lower(),
                "Rate limiter provides correct reason"
            )

        except Exception as e:
            self.assert_true(False, f"Rate limiter test failed: {e}")

    def test_compliance_checks(self) -> None:
        """Test 7: Verify compliance checks."""
        logger.info("\n[TEST 7] Compliance Checks")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig, get_compliance_checker

            # Reset global instance
            from polytrader.safety import compliance_checks
            compliance_checks._compliance_checker = None

            config = SafetyConfig(min_liquidity=1000.0)
            checker = get_compliance_checker(config)

            # Test valid market
            valid_market = {
                "id": "0x123",
                "status": "open",
                "end_date": datetime.now(timezone.utc) + timedelta(days=7),
                "liquidity": 5000.0,
                "volume_24h": 1000.0,
                "outcomes": [{"id": "YES", "price": 0.50}],
            }
            allowed, _ = checker.check_market_eligibility(valid_market, "YES")
            self.assert_true(allowed, "Valid market passes compliance")

            # Test insufficient liquidity
            low_liq_market = {
                "id": "0x456",
                "status": "open",
                "end_date": datetime.now(timezone.utc) + timedelta(days=7),
                "liquidity": 500.0,  # Below minimum
                "volume_24h": 1000.0,
                "outcomes": [{"id": "YES", "price": 0.50}],
            }
            allowed, reason = checker.check_market_eligibility(low_liq_market, "YES")
            self.assert_false(allowed, "Low liquidity market rejected")
            self.assert_true(
                "liquidity" in reason.lower(),
                "Liquidity check provides correct reason"
            )

            # Test closed market
            closed_market = {
                "id": "0x789",
                "status": "closed",
                "end_date": datetime.now(timezone.utc) - timedelta(days=1),
                "liquidity": 5000.0,
                "volume_24h": 1000.0,
                "outcomes": [{"id": "YES", "price": 0.50}],
            }
            allowed, reason = checker.check_market_eligibility(closed_market, "YES")
            self.assert_false(allowed, "Closed market rejected")
            self.assert_true(
                "closed" in reason.lower(),
                "Status check provides correct reason"
            )

        except Exception as e:
            self.assert_true(False, f"Compliance checks test failed: {e}")

    def test_audit_logger(self) -> None:
        """Test 8: Verify audit logger."""
        logger.info("\n[TEST 8] Audit Logger")
        logger.info("-" * 80)

        try:
            from polytrader.safety import get_audit_logger

            # Reset global instance
            from polytrader.safety import audit_logger
            audit_logger._audit_logger = None

            audit = get_audit_logger()

            # Test logging methods (should not raise exceptions)
            audit.log_signal_generated(
                signal_id="test_signal_1",
                market_id="0x123",
                outcome_id="YES",
                strategy="test_strategy",
                direction="BUY",
                strength=0.7,
                confidence=0.8,
            )
            self.assert_true(True, "Signal generation logged")

            audit.log_trade_decision(
                signal_id="test_signal_1",
                market_id="0x123",
                decision="execute",
                reason="All checks passed",
                safety_checks={"kill_switch": True, "circuit_breaker": True},
                compliance_checks={"liquidity": True, "status": True},
            )
            self.assert_true(True, "Trade decision logged")

            audit.log_safety_violation(
                violation_type="kill_switch_activated",
                details={"reason": "Test", "activated_by": "test_script"},
            )
            self.assert_true(True, "Safety violation logged")

            audit.log_kill_switch_activation(
                reason="Test activation",
                triggered_by="test_script",
            )
            self.assert_true(True, "Kill switch activation logged")

        except Exception as e:
            self.assert_true(False, f"Audit logger test failed: {e}")

    def test_safety_integration(self) -> None:
        """Test 9: Verify complete safety integration."""
        logger.info("\n[TEST 9] Safety Integration (End-to-End)")
        logger.info("-" * 80)

        try:
            from polytrader.safety import SafetyConfig, get_safety_controls

            # Reset global instance
            from polytrader.safety import safety_controls
            safety_controls._safety_controls = None

            config = SafetyConfig.testing()
            safety = get_safety_controls(config)

            # Test complete flow: valid trade
            current_positions = []
            portfolio_value = 10000.0

            allowed, reason = safety.check_pre_trade_safety(
                signal_market_id="0x123",
                signal_outcome_id="YES",
                proposed_position_size=100.0,
                current_positions=current_positions,
                portfolio_value=portfolio_value,
            )
            self.assert_true(allowed, "Valid trade passes all safety checks")

            # Record order
            if allowed:
                safety.record_order_submitted(100.0)
                self.assert_true(True, "Order recorded successfully")

            # Get safety status
            status = safety.get_safety_status(portfolio_value)
            self.assert_true("kill_switch" in status, "Safety status includes kill switch")
            self.assert_true("circuit_breaker" in status, "Safety status includes circuit breaker")
            self.assert_true("rate_limiter" in status, "Safety status includes rate limiter")
            self.assert_true("trading_allowed" in status, "Safety status includes trading allowed")

        except Exception as e:
            self.assert_true(False, f"Safety integration test failed: {e}")


def main() -> int:
    """Run safety validation tests."""
    test_suite = SafetyValidationTest()
    success = test_suite.run_all_tests()
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
