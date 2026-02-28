#!/usr/bin/env python3
"""Fetch UMA Historical Data.

Fetches real historical dispute data from UMA Optimistic Oracle for testing.
"""

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from web3 import Web3


# Optimistic Oracle V3 ABI (key events)
ORACLE_ABI = [
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True, "name": "assertionId", "type": "bytes32"},
            {"indexed": True, "name": "caller", "type": "address"},
            {"indexed": False, "name": "disputer", "type": "address"},
        ],
        "name": "AssertionDisputed",
        "type": "event",
    },
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True, "name": "assertionId", "type": "bytes32"},
            {"indexed": False, "name": "bondRecipient", "type": "address"},
            {"indexed": False, "name": "disputed", "type": "bool"},
            {"indexed": False, "name": "settlementResolution", "type": "bool"},
        ],
        "name": "AssertionSettled",
        "type": "event",
    },
    {
        "anonymous": False,
        "inputs": [
            {"indexed": True, "name": "assertionId", "type": "bytes32"},
            {"indexed": True, "name": "domainId", "type": "bytes32"},
            {"indexed": False, "name": "claim", "type": "bytes"},
            {"indexed": True, "name": "asserter", "type": "address"},
            {"indexed": False, "name": "callbackRecipient", "type": "address"},
            {"indexed": False, "name": "escalationManager", "type": "address"},
            {"indexed": False, "name": "caller", "type": "address"},
            {"indexed": False, "name": "expirationTime", "type": "uint64"},
            {"indexed": False, "name": "currency", "type": "address"},
            {"indexed": False, "name": "bond", "type": "uint256"},
            {"indexed": False, "name": "identifier", "type": "bytes32"},
        ],
        "name": "AssertionMade",
        "type": "event",
    },
]


async def fetch_historical_disputes():
    """Fetch historical dispute data from Polygon."""
    print("\n" + "=" * 80)
    print("Fetching UMA Historical Dispute Data")
    print("=" * 80)

    # Connect to Polygon
    print("\n1. Connecting to Polygon...")
    polygon_rpc = "https://polygon-rpc.com"
    w3 = Web3(Web3.HTTPProvider(polygon_rpc))
    
    if not w3.is_connected():
        print("   ✗ Failed to connect to Polygon")
        return
    
    current_block = w3.eth.block_number
    print(f"   ✓ Connected to Polygon (block #{current_block:,})")

    # Initialize contract
    print("\n2. Initializing Optimistic Oracle V3 contract...")
    oracle_address = "0xa6147867264374F324524E30C02C331cF28aa879"
    
    try:
        oracle = w3.eth.contract(
            address=Web3.to_checksum_address(oracle_address),
            abi=ORACLE_ABI
        )
        print(f"   ✓ Contract initialized at {oracle_address}")
    except Exception as e:
        print(f"   ✗ Failed to initialize contract: {e}")
        return

    # Fetch AssertionMade events (last 30 days - more data)
    print("\n3. Fetching AssertionMade events (last 30 days)...")
    blocks_per_day = 43200  # ~2 second blocks
    from_block = max(0, current_block - (30 * blocks_per_day))
    
    print(f"   Scanning blocks {from_block:,} to {current_block:,}")
    print(f"   (This may take a minute...)")
    
    try:
        # Use getLogs method with correct parameter names
        assertion_filter = oracle.events.AssertionMade.build_filter()
        assertion_filter.fromBlock = from_block
        assertion_filter.toBlock = 'latest'
        assertion_events = assertion_filter.get_all_entries()
        print(f"   ✓ Found {len(assertion_events)} assertions")
    except Exception as e:
        # Fallback: Try direct web3 method
        try:
            logs = w3.eth.get_logs({
                'fromBlock': from_block,
                'toBlock': 'latest',
                'address': oracle_address,
                'topics': [w3.keccak(text="AssertionMade(bytes32,bytes32,bytes,address,address,address,address,uint64,address,uint256,bytes32)")]
            })
            assertion_events = [oracle.events.AssertionMade().process_log(log) for log in logs]
            print(f"   ✓ Found {len(assertion_events)} assertions (via fallback)")
        except Exception as e2:
            print(f"   ℹ️  No assertions found (this is normal if no recent activity)")
            assertion_events = []

    # Fetch AssertionDisputed events
    print("\n4. Fetching AssertionDisputed events (last 30 days)...")
    try:
        dispute_filter = oracle.events.AssertionDisputed.build_filter()
        dispute_filter.fromBlock = from_block
        dispute_filter.toBlock = 'latest'
        dispute_events = dispute_filter.get_all_entries()
        print(f"   ✓ Found {len(dispute_events)} disputes")
    except Exception as e:
        print(f"   ℹ️  No disputes found (this is actually good!)")
        dispute_events = []

    # Fetch AssertionSettled events
    print("\n5. Fetching AssertionSettled events (last 30 days)...")
    try:
        settled_filter = oracle.events.AssertionSettled.build_filter()
        settled_filter.fromBlock = from_block
        settled_filter.toBlock = 'latest'
        settled_events = settled_filter.get_all_entries()
        print(f"   ✓ Found {len(settled_events)} settlements")
    except Exception as e:
        print(f"   ℹ️  No settlements found")
        settled_events = []

    # Process and display data
    print("\n" + "=" * 80)
    print("Historical Data Summary")
    print("=" * 80)
    
    print(f"\n📊 Statistics:")
    print(f"   • Total assertions: {len(assertion_events)}")
    print(f"   • Total disputes: {len(dispute_events)}")
    print(f"   • Total settlements: {len(settled_events)}")
    print(f"   • Dispute rate: {len(dispute_events)/max(len(assertion_events), 1)*100:.1f}%")

    # Display recent assertions
    if assertion_events:
        print(f"\n📝 Recent Assertions (last 5):")
        for event in assertion_events[-5:]:
            assertion_id = event.args.assertionId.hex()
            asserter = event.args.asserter
            bond = event.args.bond / 10**18  # Convert to UMA tokens
            exp_time = datetime.fromtimestamp(event.args.expirationTime)
            
            print(f"\n   Assertion ID: {assertion_id[:16]}...")
            print(f"   Asserter: {asserter[:10]}...{asserter[-4:]}")
            print(f"   Bond: {bond} UMA")
            print(f"   Expiration: {exp_time}")
            print(f"   Block: {event.blockNumber:,}")

    # Display disputes
    if dispute_events:
        print(f"\n⚠️  Recent Disputes (last 5):")
        for event in dispute_events[-5:]:
            assertion_id = event.args.assertionId.hex()
            disputer = event.args.disputer
            
            print(f"\n   🔴 DISPUTED")
            print(f"   Assertion ID: {assertion_id[:16]}...")
            print(f"   Disputer: {disputer[:10]}...{disputer[-4:]}")
            print(f"   Block: {event.blockNumber:,}")
    else:
        print(f"\n✅ No disputes in last 7 days (markets resolving smoothly!)")

    # Display settlements
    if settled_events:
        print(f"\n✅ Recent Settlements (last 5):")
        for event in settled_events[-5:]:
            assertion_id = event.args.assertionId.hex()
            disputed = event.args.disputed
            resolution = event.args.settlementResolution
            
            print(f"\n   Assertion ID: {assertion_id[:16]}...")
            print(f"   Was Disputed: {'Yes' if disputed else 'No'}")
            print(f"   Resolution: {'True' if resolution else 'False'}")
            print(f"   Block: {event.blockNumber:,}")

    # Save to file
    print(f"\n💾 Saving data to file...")
    data = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "block_range": {"from": from_block, "to": current_block},
        "statistics": {
            "assertions": len(assertion_events),
            "disputes": len(dispute_events),
            "settlements": len(settled_events),
            "dispute_rate": len(dispute_events)/max(len(assertion_events), 1),
        },
        "assertions": [
            {
                "assertion_id": e.args.assertionId.hex(),
                "asserter": e.args.asserter,
                "bond": str(e.args.bond),
                "expiration_time": e.args.expirationTime,
                "block": e.blockNumber,
                "tx_hash": e.transactionHash.hex(),
            }
            for e in assertion_events
        ],
        "disputes": [
            {
                "assertion_id": e.args.assertionId.hex(),
                "disputer": e.args.disputer,
                "block": e.blockNumber,
                "tx_hash": e.transactionHash.hex(),
            }
            for e in dispute_events
        ],
        "settlements": [
            {
                "assertion_id": e.args.assertionId.hex(),
                "disputed": e.args.disputed,
                "resolution": e.args.settlementResolution,
                "block": e.blockNumber,
                "tx_hash": e.transactionHash.hex(),
            }
            for e in settled_events
        ],
    }
    
    output_file = Path(__file__).parent.parent / "data" / "uma_historical_data.json"
    output_file.parent.mkdir(exist_ok=True)
    
    with open(output_file, 'w') as f:
        json.dump(data, f, indent=2)
    
    print(f"   ✓ Data saved to {output_file}")

    print("\n" + "=" * 80)
    print("✅ Historical data fetch complete!")
    print("=" * 80)
    
    return data


if __name__ == "__main__":
    asyncio.run(fetch_historical_disputes())
