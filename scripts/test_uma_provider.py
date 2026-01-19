#!/usr/bin/env python3
"""Test UMA Data Provider.

Tests the UMA dispute data provider to ensure it can fetch:
- Active disputes from contracts
- Vote data from Snapshot
- Voter balances from token contract
"""

import asyncio
from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.data.uma.data_provider import (
    DisputeDataProvider,
    SnapshotProvider,
    UMAContractProvider,
)

logger = get_logger(__name__)


async def test_contract_provider():
    """Test UMA contract provider."""
    print("\n" + "=" * 80)
    print("Testing UMA Contract Provider")
    print("=" * 80)

    provider = UMAContractProvider()

    # Test 1: Fetch disputed assertions
    print("\n1. Fetching disputed assertions...")
    try:
        disputes = await provider.fetch_disputed_assertions(from_block=0, to_block="latest")
        print(f"   ✓ Found {len(disputes)} disputed assertions")
        if disputes:
            print(f"   Sample: {disputes[0]}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Test 2: Fetch UMA token balance (example address)
    print("\n2. Fetching UMA token balance...")
    try:
        # Use a known address with UMA tokens (example)
        test_address = "0x7a16fF8270133F063aAb6C9977183D9e72835428"  # Random example
        balance = await provider.fetch_uma_balance(test_address)
        print(f"   ✓ Balance for {test_address[:10]}...: {balance} UMA")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Test 3: Fetch total supply
    print("\n3. Fetching UMA total supply...")
    try:
        supply = await provider.fetch_total_supply()
        print(f"   ✓ Total supply: {supply:,.0f} UMA")
    except Exception as e:
        print(f"   ✗ Error: {e}")


async def test_snapshot_provider():
    """Test Snapshot provider."""
    print("\n" + "=" * 80)
    print("Testing Snapshot Provider")
    print("=" * 80)

    provider = SnapshotProvider(snapshot_space="uma.eth")

    # Test 1: Fetch proposals
    print("\n1. Fetching UMA proposals...")
    try:
        proposals = await provider.fetch_proposals(state="all", limit=5)
        print(f"   ✓ Found {len(proposals)} proposals")
        if proposals:
            print(f"   Latest: {proposals[0].get('title', 'N/A')}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Test 2: Fetch votes for a proposal
    print("\n2. Fetching votes for first proposal...")
    try:
        if proposals:
            proposal_id = proposals[0]["id"]
            votes = await provider.fetch_votes(proposal_id)
            print(f"   ✓ Found {len(votes)} votes")
            if votes:
                print(f"   Sample voter: {votes[0].get('voter', 'N/A')}")
        else:
            print("   - No proposals to fetch votes for")
    except Exception as e:
        print(f"   ✗ Error: {e}")


async def test_dispute_data_provider():
    """Test integrated dispute data provider."""
    print("\n" + "=" * 80)
    print("Testing Dispute Data Provider")
    print("=" * 80)

    provider = DisputeDataProvider()

    # Test 1: Fetch active disputes
    print("\n1. Fetching active disputes...")
    try:
        disputes = await provider.fetch_active_disputes()
        print(f"   ✓ Found {len(disputes)} active disputes")
        if disputes:
            dispute = disputes[0]
            print(f"   Sample dispute:")
            print(f"     ID: {dispute.dispute_id}")
            print(f"     Market: {dispute.market_id}")
            print(f"     Status: {dispute.status}")
            print(f"     Disputed at: {dispute.disputed_at}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Test 2: Fetch dispute votes
    print("\n2. Fetching dispute votes...")
    try:
        if disputes:
            dispute_id = disputes[0].dispute_id
            vote_data = await provider.fetch_dispute_votes(dispute_id)
            print(f"   ✓ Votes for: {vote_data['votes_for']}")
            print(f"   ✓ Votes against: {vote_data['votes_against']}")
            print(f"   ✓ Total votes: {vote_data['total_votes']}")
        else:
            print("   - No disputes to fetch votes for")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Test 3: Fetch voter info
    print("\n3. Fetching voter info...")
    try:
        # Use a test address
        test_address = "0x7a16fF8270133F063aAb6C9977183D9e72835428"
        voter = await provider.fetch_voter_info(test_address)
        if voter:
            print(f"   ✓ Voter: {voter.voter_address[:10]}...")
            print(f"   ✓ Balance: {voter.uma_token_balance} UMA")
            print(f"   ✓ Voting power: {voter.voting_power * 100:.2f}%")
            print(f"   ✓ Is whale: {voter.is_whale}")
        else:
            print("   - No voter info found")
    except Exception as e:
        print(f"   ✗ Error: {e}")


async def main():
    """Run all tests."""
    print("\n" + "=" * 80)
    print("UMA Data Provider Test Suite")
    print("=" * 80)

    try:
        # Test individual providers
        await test_contract_provider()
        await test_snapshot_provider()

        # Test integrated provider
        await test_dispute_data_provider()

        print("\n" + "=" * 80)
        print("Tests Complete!")
        print("=" * 80)

    except Exception as e:
        print(f"\n✗ Test suite failed: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
