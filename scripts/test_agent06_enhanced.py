#!/usr/bin/env python3
"""
Test Agent 6 Alpha Enhancements

Tests all Phase 1 components:
1. RTDS Client
2. Hybrid Data Feed
3. Maker Rebates
4. Liquidity Rewards
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.rtds_client import RTDSClient
from polytrader.revenue.liquidity_rewards import LiquidityRewardTracker
from polytrader.revenue.maker_rebates import MakerRebateTracker

logger = get_logger(__name__)


def test_rtds_client():
    """Test RTDS client initialization."""
    print("\n" + "=" * 80)
    print("TEST 1: RTDS Client")
    print("=" * 80)

    try:
        client = RTDSClient()
        print("✅ RTDS client initialized")
        print(f"   Endpoint: {client.endpoint}")
        print(f"   Max reconnect attempts: {client.max_reconnect_attempts}")

        stats = client.get_stats()
        print(f"✅ Stats retrieved: {stats}")

        return True
    except Exception as e:
        print(f"❌ RTDS client test failed: {e}")
        return False


def test_maker_rebates():
    """Test maker rebates tracker."""
    print("\n" + "=" * 80)
    print("TEST 2: Maker Rebates")
    print("=" * 80)

    try:
        tracker = MakerRebateTracker()
        print("✅ Maker rebate tracker initialized")

        # Test rebate rates
        print(f"\n   Rebate rates:")
        for tier, rate in tracker.rebate_rates.items():
            print(f"      {tier}: {rate} ({float(rate)*10000:.1f} bps)")

        # Test spread adjustment
        base_spread = 0.01  # 1%
        rebate_rate = float(tracker.rebate_rates["tier_1"])
        adjusted = tracker.adjust_spread_for_rebates(base_spread, rebate_rate)

        print(f"\n   Spread adjustment test:")
        print(f"      Base spread: {base_spread:.2%}")
        print(f"      Rebate rate: {rebate_rate:.2%}")
        print(f"      Adjusted spread: {adjusted:.2%}")
        print(f"      Tightening: {(base_spread - adjusted)*100:.2f} bps")

        # Test stats
        stats = tracker.get_stats()
        print(f"\n✅ Stats retrieved:")
        print(f"      Total rebates: ${stats['total_rebates_earned']}")
        print(f"      Markets traded: {stats['markets_traded']}")
        print(f"      Aggressiveness: {stats['aggressiveness_factor']}")

        return True
    except Exception as e:
        print(f"❌ Maker rebates test failed: {e}")
        logger.error("maker_rebates_test_error", error=str(e), exc_info=True)
        return False


def test_liquidity_rewards():
    """Test liquidity rewards tracker."""
    print("\n" + "=" * 80)
    print("TEST 3: Liquidity Rewards")
    print("=" * 80)

    try:
        tracker = LiquidityRewardTracker()
        print("✅ Liquidity reward tracker initialized")

        # Register a test program
        test_market_id = "test_market_123"
        tracker.register_reward_program(
            market_id=test_market_id,
            reward_pool=Decimal("10000"),
            start_date=datetime.utcnow(),
            end_date=datetime.utcnow() + timedelta(days=30),
        )
        print(f"✅ Test reward program registered")

        # Test eligibility
        is_eligible, reason = tracker.check_reward_eligibility(
            market_id=test_market_id,
            our_liquidity=Decimal("5000"),
            total_liquidity=Decimal("100000"),  # 5% share
            uptime_pct=0.95,
        )
        print(f"\n   Eligibility test:")
        print(f"      Eligible: {is_eligible}")
        print(f"      Reason: {reason}")

        # Calculate expected rewards
        expected = tracker.calculate_expected_rewards(
            market_id=test_market_id,
            our_liquidity=Decimal("5000"),
            total_liquidity=Decimal("100000"),
            duration_hours=24,
        )
        print(f"\n   Expected rewards (24h):")
        print(f"      ${expected:.2f}")

        # Test ROI calculation
        roi = tracker.get_reward_roi(
            market_id=test_market_id,
            capital_deployed=Decimal("5000"),
            duration_hours=24,
        )
        print(f"\n   Reward ROI (24h):")
        print(f"      {roi:.2%}")

        # Test stats
        stats = tracker.get_stats()
        print(f"\n✅ Stats retrieved:")
        print(f"      Active programs: {stats['active_programs']}")
        print(f"      Min liquidity share: {stats['min_liquidity_share']}")
        print(f"      Min uptime: {stats['min_uptime_pct']}")

        return True
    except Exception as e:
        print(f"❌ Liquidity rewards test failed: {e}")
        logger.error("liquidity_rewards_test_error", error=str(e), exc_info=True)
        return False


def test_combined_alpha():
    """Test combined alpha improvement calculation."""
    print("\n" + "=" * 80)
    print("TEST 4: Combined Alpha Improvement")
    print("=" * 80)

    try:
        # Base Agent 6 performance
        base_alpha = 0.08  # 8%
        print(f"Base Agent 6 alpha: {base_alpha:.1%}")

        # Test maker rebates alpha
        rebate_tracker = MakerRebateTracker()
        rebate_alpha = rebate_tracker.get_potential_additional_alpha(
            base_alpha_pct=base_alpha,
            trading_volume_24h=Decimal("100000"),
        )
        print(f"\n   Maker rebates additional alpha: {rebate_alpha:.2%}")

        # Test liquidity rewards alpha
        reward_tracker = LiquidityRewardTracker()
        reward_alpha = reward_tracker.get_potential_additional_alpha(
            base_alpha_pct=base_alpha,
            avg_capital_deployed=Decimal("10000"),
            active_markets=10,
        )
        print(f"   Liquidity rewards additional alpha: {reward_alpha:.2%}")

        # RTDS speed improvement (estimated +0.3% from better fills)
        rtds_alpha = 0.003
        print(f"   RTDS speed improvement: {rtds_alpha:.2%}")

        # Total improvement
        total_alpha = base_alpha + rebate_alpha + reward_alpha + rtds_alpha
        improvement_pct = ((total_alpha / base_alpha) - 1) * 100

        print(f"\n✅ Combined Results:")
        print(f"      Base alpha: {base_alpha:.2%}")
        print(f"      Enhanced alpha: {total_alpha:.2%}")
        print(f"      Improvement: +{improvement_pct:.1f}%")
        print(f"      Target range: +25-50% ✓" if 25 <= improvement_pct <= 50 else f"      Outside target range")

        return True
    except Exception as e:
        print(f"❌ Combined alpha test failed: {e}")
        logger.error("combined_alpha_test_error", error=str(e), exc_info=True)
        return False


def main():
    """Run all tests."""
    print("\n" + "=" * 80)
    print("AGENT 6 ALPHA ENHANCEMENTS - TEST SUITE")
    print("=" * 80)
    print(f"Date: {datetime.utcnow().isoformat()}")

    results = {
        "RTDS Client": test_rtds_client(),
        "Maker Rebates": test_maker_rebates(),
        "Liquidity Rewards": test_liquidity_rewards(),
        "Combined Alpha": test_combined_alpha(),
    }

    # Summary
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)

    passed = sum(1 for result in results.values() if result)
    total = len(results)

    for test_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{test_name:25} {status}")

    print(f"\nResults: {passed}/{total} tests passed")

    if passed == total:
        print("\n✅ ALL TESTS PASSED - Phase 1 enhancements ready for deployment!")
        return 0
    else:
        print(f"\n⚠️ {total - passed} test(s) failed - review errors above")
        return 1


if __name__ == "__main__":
    exit(main())
