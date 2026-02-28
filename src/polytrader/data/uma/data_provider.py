"""UMA Data Provider.

Fetches UMA dispute and voter data from:
- UMA Protocol contracts (Polygon/Ethereum)
- Snapshot API for voting data
- UMA token balances
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

import aiohttp
from web3 import Web3
from web3.contract import Contract

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.uma.models import UMADispute, UMAVoter, VoteRecord

logger = get_logger(__name__)


# UMA Optimistic Oracle V3 ABI (simplified - key events/functions)
OPTIMISTIC_ORACLE_ABI = [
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
        "inputs": [{"name": "assertionId", "type": "bytes32"}],
        "name": "getAssertion",
        "outputs": [
            {
                "components": [
                    {"name": "escalationManagerSettings", "type": "tuple"},
                    {"name": "asserter", "type": "address"},
                    {"name": "assertionTime", "type": "uint64"},
                    {"name": "settled", "type": "bool"},
                    {"name": "currency", "type": "address"},
                    {"name": "expirationTime", "type": "uint64"},
                    {"name": "settlementResolution", "type": "bool"},
                    {"name": "domainId", "type": "bytes32"},
                    {"name": "identifier", "type": "bytes32"},
                    {"name": "bond", "type": "uint256"},
                    {"name": "callbackRecipient", "type": "address"},
                    {"name": "disputer", "type": "address"},
                ],
                "name": "",
                "type": "tuple",
            }
        ],
        "stateMutability": "view",
        "type": "function",
    },
]

# UMA Token ABI (simplified)
UMA_TOKEN_ABI = [
    {
        "constant": True,
        "inputs": [{"name": "account", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "totalSupply",
        "outputs": [{"name": "", "type": "uint256"}],
        "type": "function",
    },
]


class UMAContractProvider:
    """Provider for UMA Protocol contract data."""

    def __init__(
        self,
        polygon_rpc_url: Optional[str] = None,
        ethereum_rpc_url: Optional[str] = None,
        optimistic_oracle_address: Optional[str] = None,
        uma_token_address: Optional[str] = None,
    ):
        """Initialize contract provider.

        Args:
            polygon_rpc_url: Polygon RPC URL.
            ethereum_rpc_url: Ethereum RPC URL.
            optimistic_oracle_address: Optimistic Oracle V3 contract address.
            uma_token_address: UMA token contract address.
        """
        settings = get_settings()

        # RPC URLs
        self.polygon_rpc = polygon_rpc_url or getattr(
            settings, "polygon_rpc_url", "https://polygon-rpc.com"
        )
        self.ethereum_rpc = ethereum_rpc_url or getattr(
            settings, "ethereum_rpc_url", "https://eth.llamarpc.com"
        )

        # Contract addresses
        self.optimistic_oracle_address = optimistic_oracle_address or getattr(
            settings,
            "uma_optimistic_oracle_address",
            "0xa6147867264374F324524E30C02C331cF28aa879",  # Polygon mainnet
        )
        self.uma_token_address = uma_token_address or getattr(
            settings,
            "uma_token_address",
            "0x3e5d9D8a63CC8a88748f229999CF59487e90721e",  # Ethereum mainnet
        )

        # Initialize Web3 instances
        self.w3_polygon = Web3(Web3.HTTPProvider(self.polygon_rpc))
        self.w3_ethereum = Web3(Web3.HTTPProvider(self.ethereum_rpc))

        # Initialize contracts
        self.optimistic_oracle: Optional[Contract] = None
        self.uma_token: Optional[Contract] = None

        try:
            self.optimistic_oracle = self.w3_polygon.eth.contract(
                address=Web3.to_checksum_address(self.optimistic_oracle_address),
                abi=OPTIMISTIC_ORACLE_ABI,
            )
            self.uma_token = self.w3_ethereum.eth.contract(
                address=Web3.to_checksum_address(self.uma_token_address),
                abi=UMA_TOKEN_ABI,
            )
            logger.info("uma_contracts_initialized")
        except Exception as e:
            logger.warning("uma_contract_initialization_failed", error=str(e))

    async def fetch_disputed_assertions(
        self,
        from_block: int = 0,
        to_block: str = "latest",
    ) -> List[Dict]:
        """Fetch disputed assertions from Optimistic Oracle.

        Args:
            from_block: Starting block number.
            to_block: Ending block number or 'latest'.

        Returns:
            List of dispute events.
        """
        if not self.optimistic_oracle:
            logger.warning("optimistic_oracle_not_initialized")
            return []

        try:
            # Get AssertionDisputed events
            event_filter = self.optimistic_oracle.events.AssertionDisputed.create_filter(
                fromBlock=from_block, toBlock=to_block
            )
            events = event_filter.get_all_entries()

            disputes = []
            for event in events:
                disputes.append(
                    {
                        "assertion_id": event.args.assertionId.hex(),
                        "disputer": event.args.disputer,
                        "block_number": event.blockNumber,
                        "transaction_hash": event.transactionHash.hex(),
                        "timestamp": self._get_block_timestamp(
                            event.blockNumber, self.w3_polygon
                        ),
                    }
                )

            logger.info("disputed_assertions_fetched", count=len(disputes))
            return disputes

        except Exception as e:
            logger.error("fetch_disputed_assertions_failed", error=str(e), exc_info=True)
            return []

    async def fetch_assertion_details(self, assertion_id: str) -> Optional[Dict]:
        """Fetch assertion details.

        Args:
            assertion_id: Assertion ID (hex string).

        Returns:
            Assertion details or None.
        """
        if not self.optimistic_oracle:
            return None

        try:
            assertion_id_bytes = bytes.fromhex(assertion_id.replace("0x", ""))
            assertion = self.optimistic_oracle.functions.getAssertion(
                assertion_id_bytes
            ).call()

            return {
                "asserter": assertion[1],
                "assertion_time": assertion[2],
                "settled": assertion[3],
                "expiration_time": assertion[5],
                "settlement_resolution": assertion[6],
                "bond": assertion[9],
                "disputer": assertion[11],
            }

        except Exception as e:
            logger.error(
                "fetch_assertion_details_failed",
                assertion_id=assertion_id,
                error=str(e),
                exc_info=True,
            )
            return None

    async def fetch_uma_balance(self, address: str) -> Decimal:
        """Fetch UMA token balance for an address.

        Args:
            address: Ethereum address.

        Returns:
            UMA token balance.
        """
        if not self.uma_token:
            return Decimal("0")

        try:
            balance_wei = self.uma_token.functions.balanceOf(
                Web3.to_checksum_address(address)
            ).call()
            balance = Decimal(balance_wei) / Decimal(10**18)  # UMA has 18 decimals
            return balance

        except Exception as e:
            logger.error(
                "fetch_uma_balance_failed", address=address, error=str(e), exc_info=True
            )
            return Decimal("0")

    async def fetch_total_supply(self) -> Decimal:
        """Fetch total UMA token supply.

        Returns:
            Total supply in UMA tokens.
        """
        if not self.uma_token:
            return Decimal("1000000000")  # Default fallback

        try:
            supply_wei = self.uma_token.functions.totalSupply().call()
            supply = Decimal(supply_wei) / Decimal(10**18)
            return supply

        except Exception as e:
            logger.error("fetch_total_supply_failed", error=str(e), exc_info=True)
            return Decimal("1000000000")  # Default fallback

    def _get_block_timestamp(self, block_number: int, w3: Web3) -> datetime:
        """Get timestamp for a block.

        Args:
            block_number: Block number.
            w3: Web3 instance.

        Returns:
            Block timestamp.
        """
        try:
            block = w3.eth.get_block(block_number)
            return datetime.fromtimestamp(block.timestamp)
        except (ValueError, TypeError, AttributeError) as e:
            logger.debug(
                "block_timestamp_fetch_failed",
                block_number=block_number,
                error=str(e)
            )
            return datetime.now(timezone.utc)


class SnapshotProvider:
    """Provider for Snapshot voting data."""

    def __init__(self, snapshot_space: str = "uma.eth"):
        """Initialize Snapshot provider.

        Args:
            snapshot_space: Snapshot space ID.
        """
        self.snapshot_space = snapshot_space
        self.api_url = "https://hub.snapshot.org/graphql"

    async def fetch_proposals(
        self,
        state: str = "all",
        limit: int = 20,
    ) -> List[Dict]:
        """Fetch proposals from Snapshot.

        Args:
            state: Proposal state ('all', 'active', 'closed').
            limit: Maximum proposals to fetch.

        Returns:
            List of proposals.
        """
        query = """
        query Proposals($space: String!, $state: String!, $first: Int!) {
          proposals(
            where: { space: $space, state: $state }
            first: $first
            orderBy: "created"
            orderDirection: desc
          ) {
            id
            title
            body
            choices
            start
            end
            snapshot
            state
            author
            space {
              id
              name
            }
          }
        }
        """

        variables = {"space": self.snapshot_space, "state": state, "first": limit}

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.api_url, json={"query": query, "variables": variables}
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        proposals = data.get("data", {}).get("proposals", [])
                        logger.info("snapshot_proposals_fetched", count=len(proposals))
                        return proposals
                    else:
                        logger.warning(
                            "snapshot_proposals_fetch_failed", status=response.status
                        )
                        return []

        except Exception as e:
            logger.error("snapshot_proposals_fetch_failed", error=str(e), exc_info=True)
            return []

    async def fetch_votes(self, proposal_id: str) -> List[Dict]:
        """Fetch votes for a proposal.

        Args:
            proposal_id: Proposal ID.

        Returns:
            List of votes.
        """
        query = """
        query Votes($proposal: String!) {
          votes(where: { proposal: $proposal }) {
            id
            voter
            created
            choice
            vp
            vp_by_strategy
          }
        }
        """

        variables = {"proposal": proposal_id}

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.api_url, json={"query": query, "variables": variables}
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        votes = data.get("data", {}).get("votes", [])
                        logger.info(
                            "snapshot_votes_fetched",
                            proposal_id=proposal_id,
                            count=len(votes),
                        )
                        return votes
                    else:
                        logger.warning(
                            "snapshot_votes_fetch_failed",
                            proposal_id=proposal_id,
                            status=response.status,
                        )
                        return []

        except Exception as e:
            logger.error(
                "snapshot_votes_fetch_failed",
                proposal_id=proposal_id,
                error=str(e),
                exc_info=True,
            )
            return []


class DisputeDataProvider:
    """Provider for fetching UMA dispute data.

    Integrates with:
    - UMA Protocol contracts (Polygon/Ethereum)
    - UMA Snapshot voting
    - Polymarket resolution announcements
    """

    def __init__(
        self,
        contract_provider: Optional[UMAContractProvider] = None,
        snapshot_provider: Optional[SnapshotProvider] = None,
    ):
        """Initialize data provider.

        Args:
            contract_provider: Contract provider instance.
            snapshot_provider: Snapshot provider instance.
        """
        self.contract_provider = contract_provider or UMAContractProvider()
        self.snapshot_provider = snapshot_provider or SnapshotProvider()

        # Cache
        self._cache: Dict[str, any] = {}
        self._cache_ttl = timedelta(minutes=5)
        self._last_fetch: Dict[str, datetime] = {}

        logger.info("dispute_data_provider_initialized")

    async def fetch_active_disputes(self) -> List[UMADispute]:
        """Fetch all active disputes from UMA oracle.

        Returns:
            List of active disputes.
        """
        # Check cache
        cache_key = "active_disputes"
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            # Fetch disputed assertions from last 30 days
            current_block = self.contract_provider.w3_polygon.eth.block_number
            blocks_per_day = 43200  # ~2 second blocks on Polygon
            from_block = max(0, current_block - (30 * blocks_per_day))

            dispute_events = await self.contract_provider.fetch_disputed_assertions(
                from_block=from_block
            )

            disputes = []
            for event in dispute_events:
                # Fetch assertion details
                assertion = await self.contract_provider.fetch_assertion_details(
                    event["assertion_id"]
                )

                if not assertion:
                    continue

                # Skip if already settled
                if assertion["settled"]:
                    continue

                # Create UMADispute object
                dispute = UMADispute(
                    dispute_id=event["assertion_id"],
                    market_id=self._extract_market_id(event),
                    disputed_at=event["timestamp"],
                    disputer_address=event["disputer"],
                    original_outcome="YES",  # Would need to parse from assertion
                    disputed_outcome="NO",  # Would need to parse from assertion
                    bond_amount=Decimal(assertion["bond"]) / Decimal(10**18),
                    status="voting",
                    voting_ends_at=datetime.fromtimestamp(assertion["expiration_time"]),
                    metadata={
                        "assertion_time": assertion["assertion_time"],
                        "asserter": assertion["asserter"],
                        "transaction_hash": event["transaction_hash"],
                    },
                )

                disputes.append(dispute)

            # Cache results
            self._cache[cache_key] = disputes
            self._last_fetch[cache_key] = datetime.now(timezone.utc)

            logger.info("active_disputes_fetched", count=len(disputes))
            return disputes

        except Exception as e:
            logger.error("fetch_active_disputes_failed", error=str(e), exc_info=True)
            return []

    async def fetch_dispute_votes(self, dispute_id: str) -> Dict[str, any]:
        """Fetch vote data for a dispute.

        Args:
            dispute_id: Dispute ID.

        Returns:
            Vote data including revealed and unrevealed votes.
        """
        # Check cache
        cache_key = f"dispute_votes_{dispute_id}"
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            # Try to find corresponding Snapshot proposal
            proposals = await self.snapshot_provider.fetch_proposals(state="all", limit=50)

            matching_proposal = None
            for proposal in proposals:
                # Match by dispute ID in proposal body or title
                if dispute_id.lower() in proposal.get("body", "").lower():
                    matching_proposal = proposal
                    break

            if not matching_proposal:
                logger.debug("no_snapshot_proposal_found", dispute_id=dispute_id)
                return {"votes_for": Decimal("0"), "votes_against": Decimal("0"), "votes": []}

            # Fetch votes for the proposal
            votes = await self.snapshot_provider.fetch_votes(matching_proposal["id"])

            # Aggregate votes
            votes_for = Decimal("0")
            votes_against = Decimal("0")
            vote_records = []

            for vote in votes:
                vote_power = Decimal(str(vote.get("vp", 0)))
                choice = vote.get("choice")

                # Assuming choice 1 = for, choice 2 = against
                if choice == 1:
                    votes_for += vote_power
                elif choice == 2:
                    votes_against += vote_power

                vote_records.append(
                    {
                        "voter": vote["voter"],
                        "voted_at": datetime.fromtimestamp(vote["created"]),
                        "vote_direction": "for" if choice == 1 else "against",
                        "vote_amount": vote_power,
                    }
                )

            result = {
                "votes_for": votes_for,
                "votes_against": votes_against,
                "votes": vote_records,
                "total_votes": len(vote_records),
            }

            # Cache results
            self._cache[cache_key] = result
            self._last_fetch[cache_key] = datetime.now(timezone.utc)

            logger.info(
                "dispute_votes_fetched",
                dispute_id=dispute_id,
                votes_for=float(votes_for),
                votes_against=float(votes_against),
            )

            return result

        except Exception as e:
            logger.error(
                "fetch_dispute_votes_failed", dispute_id=dispute_id, error=str(e), exc_info=True
            )
            return {"votes_for": Decimal("0"), "votes_against": Decimal("0"), "votes": []}

    async def fetch_voter_info(self, voter_address: str) -> Optional[UMAVoter]:
        """Fetch voter information.

        Args:
            voter_address: Voter wallet address.

        Returns:
            Voter info if found.
        """
        # Check cache
        cache_key = f"voter_{voter_address}"
        if self._is_cache_valid(cache_key):
            return self._cache[cache_key]

        try:
            # Fetch UMA token balance
            balance = await self.contract_provider.fetch_uma_balance(voter_address)

            # Fetch total supply to calculate voting power
            total_supply = await self.contract_provider.fetch_total_supply()
            voting_power = float(balance / total_supply) if total_supply > 0 else 0.0

            # Create voter object
            voter = UMAVoter(
                voter_address=voter_address,
                uma_token_balance=balance,
                voting_power=voting_power,
                is_whale=voting_power >= 0.05,  # 5% threshold
                last_updated=datetime.now(timezone.utc),
            )

            # Cache result
            self._cache[cache_key] = voter
            self._last_fetch[cache_key] = datetime.now(timezone.utc)

            logger.debug(
                "voter_info_fetched",
                voter_address=voter_address,
                balance=float(balance),
                voting_power=voting_power,
            )

            return voter

        except Exception as e:
            logger.error(
                "fetch_voter_info_failed",
                voter_address=voter_address,
                error=str(e),
                exc_info=True,
            )
            return None

    async def get_voting_power_distribution(self) -> Dict[str, float]:
        """Get distribution of voting power across voters.

        Returns:
            Map of voter_address to voting_power percentage.

        Note:
            This would require querying all UMA token holders,
            which is expensive. For now, returns empty dict.
        """
        logger.warning("get_voting_power_distribution_not_fully_implemented")
        return {}

    def _is_cache_valid(self, key: str) -> bool:
        """Check if cache entry is valid.

        Args:
            key: Cache key.

        Returns:
            True if cache is valid.
        """
        if key not in self._cache:
            return False

        last_fetch = self._last_fetch.get(key)
        if not last_fetch:
            return False

        return datetime.now(timezone.utc) - last_fetch < self._cache_ttl

    def _extract_market_id(self, event: Dict) -> str:
        """Extract Polymarket market ID from event.

        Args:
            event: Dispute event.

        Returns:
            Market ID (or placeholder).

        Note:
            This requires parsing assertion data or transaction input.
            For now, returns placeholder.
        """
        # TODO: Parse assertion data to extract market ID
        # Could be in assertion metadata, transaction calldata, etc.
        return f"market_{event['assertion_id'][:8]}"

    def clear_cache(self):
        """Clear all cached data."""
        self._cache.clear()
        self._last_fetch.clear()
        logger.info("dispute_data_provider_cache_cleared")
