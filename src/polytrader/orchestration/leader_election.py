"""
Leader Election for High Availability Trading Services.

STATUS: INACTIVE — Not imported by any production code.
Railway enforces numReplicas=1, making distributed leader election unnecessary.
Kept for potential future multi-instance deployment. Do not wire into trading loop
unless the deployment model changes.

Implements distributed leader election using Redis to ensure only one
trading instance executes trades at any time, preventing duplicate orders.

Features:
- Redis-based distributed locking
- Automatic failover when leader becomes unhealthy
- Graceful leader handoff
- Fencing tokens to prevent split-brain
- Graceful fallback to single-instance mode when Redis is unavailable
  (suitable for Railway/PaaS with numReplicas=1)

Usage:
    leader = LeaderElection(
        service_name="trading-loop",
        redis_url="redis://localhost:6379",
    )
    
    async with leader:
        if leader.is_leader:
            await execute_trades()
        else:
            await standby_mode()
    
Note for Railway/PaaS deployments:
    If Redis is not available and numReplicas=1, the service automatically
    runs in single-instance mode where it is always the leader.
"""

from __future__ import annotations

import asyncio
import os
import socket
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Try to import redis, fall back gracefully
try:
    import redis.asyncio as redis
    HAS_REDIS = True
except ImportError:
    HAS_REDIS = False


@dataclass
class LeaderInfo:
    """Information about the current leader."""
    
    instance_id: str
    hostname: str
    acquired_at: datetime
    last_heartbeat: datetime
    fencing_token: int


class LeaderElection:
    """Distributed leader election using Redis.
    
    Only one instance can be the leader at any time. The leader is
    responsible for executing trades. Other instances run in standby
    mode and will take over if the leader fails.
    
    The implementation uses Redis SETNX with TTL for distributed locking,
    with periodic heartbeats to maintain leadership.
    
    For Railway/PaaS environments without Redis (single replica mode),
    the service gracefully falls back to single-instance mode where
    it is always the leader.
    """
    
    def __init__(
        self,
        service_name: str,
        redis_url: Optional[str] = None,
        lease_ttl_seconds: int = 30,
        heartbeat_interval_seconds: int = 10,
        on_become_leader: Optional[Callable[[], None]] = None,
        on_lose_leadership: Optional[Callable[[], None]] = None,
    ):
        """Initialize leader election.
        
        Args:
            service_name: Name of the service (used as lock key prefix).
            redis_url: Redis connection URL.
            lease_ttl_seconds: TTL for the leader lease (should be > heartbeat * 2).
            heartbeat_interval_seconds: How often to renew leadership.
            on_become_leader: Callback when this instance becomes leader.
            on_lose_leadership: Callback when this instance loses leadership.
        """
        self.service_name = service_name
        self.redis_url = redis_url or os.environ.get("REDIS_URL", "")
        self.lease_ttl = lease_ttl_seconds
        self.heartbeat_interval = heartbeat_interval_seconds
        self.on_become_leader = on_become_leader
        self.on_lose_leadership = on_lose_leadership
        
        # Instance identification
        self.instance_id = str(uuid.uuid4())[:8]
        self.hostname = socket.gethostname()
        self.node_id = f"{self.hostname}-{self.instance_id}"
        
        # Redis keys
        self.lock_key = f"polytrader:{service_name}:leader"
        self.token_key = f"polytrader:{service_name}:fencing_token"
        self.info_key = f"polytrader:{service_name}:leader_info"
        
        # State
        self._redis: Optional["redis.Redis"] = None
        self._is_leader: bool = False
        self._fencing_token: int = 0
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._running: bool = False
        self._leader_since: Optional[datetime] = None
        self._single_instance_mode: bool = False  # Fallback when Redis unavailable
    
    @property
    def is_leader(self) -> bool:
        """Check if this instance is the current leader."""
        return self._is_leader
    
    @property
    def fencing_token(self) -> int:
        """Get the current fencing token (only valid if leader)."""
        return self._fencing_token if self._is_leader else 0
    
    @property
    def is_single_instance_mode(self) -> bool:
        """Check if running in single-instance mode (no Redis)."""
        return self._single_instance_mode
    
    async def start(self) -> None:
        """Start leader election process.
        
        This will attempt to acquire leadership and start the
        heartbeat task to maintain it. If Redis is unavailable,
        falls back to single-instance mode.
        """
        if self._running:
            return
        
        logger.info(
            "leader_election_starting",
            service=self.service_name,
            node_id=self.node_id,
        )
        
        # Check if Redis is available
        if not HAS_REDIS:
            logger.info(
                "leader_election_disabled",
                reason="redis_package_not_installed",
                note="Running in single-instance mode (always leader)"
            )
            self._enable_single_instance_mode()
            return
        
        if not self.redis_url:
            logger.info(
                "leader_election_disabled",
                reason="redis_url_not_configured",
                note="Running in single-instance mode (always leader). Set REDIS_URL to enable HA."
            )
            self._enable_single_instance_mode()
            return
        
        # Try to connect to Redis
        try:
            self._redis = redis.from_url(self.redis_url)
            # Test connection
            await self._redis.ping()
            logger.info(
                "redis_connected",
                service=self.service_name,
                redis_url=self._redact_url(self.redis_url),
            )
        except Exception as e:
            logger.warning(
                "redis_connection_failed",
                error=str(e),
                note="Falling back to single-instance mode (always leader)"
            )
            self._enable_single_instance_mode()
            return
        
        self._running = True
        
        # Try to become leader immediately
        await self._try_acquire_leadership()
        
        # Start heartbeat task
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
    
    def _enable_single_instance_mode(self) -> None:
        """Enable single-instance mode (no Redis, always leader)."""
        self._single_instance_mode = True
        self._is_leader = True
        self._running = True
        self._leader_since = datetime.now(timezone.utc)
        self._fencing_token = 1  # Always token 1 in single-instance mode
        
        # Call callback
        if self.on_become_leader:
            try:
                self.on_become_leader()
            except Exception as e:
                logger.error("on_become_leader_callback_failed", error=str(e))
        
        logger.info(
            "single_instance_mode_enabled",
            service=self.service_name,
            node_id=self.node_id,
        )
    
    @staticmethod
    def _redact_url(url: str) -> str:
        """Redact password from Redis URL for logging."""
        # Replace password in redis://user:password@host:port format
        import re
        return re.sub(r'://[^:]+:[^@]+@', '://***:***@', url)
    
    async def stop(self) -> None:
        """Stop leader election and release leadership if held."""
        if not self._running:
            return
        
        logger.info("leader_election_stopping", node_id=self.node_id)
        
        self._running = False
        
        # In single-instance mode, just mark as stopped
        if self._single_instance_mode:
            self._is_leader = False
            self._leader_since = None
            return
        
        # Cancel heartbeat task
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None
        
        # Release leadership if we have it
        if self._is_leader:
            await self._release_leadership()
        
        # Close Redis connection
        if self._redis:
            await self._redis.close()
            self._redis = None
    
    async def _try_acquire_leadership(self) -> bool:
        """Attempt to acquire leadership.
        
        Uses Redis SETNX with TTL for distributed locking.
        
        Returns:
            True if leadership was acquired.
        """
        if not self._redis:
            return False
        
        try:
            # Try to set the lock with our node ID
            acquired = await self._redis.set(
                self.lock_key,
                self.node_id,
                nx=True,  # Only set if not exists
                ex=self.lease_ttl,  # TTL in seconds
            )
            
            if acquired:
                # We got the lock! Increment fencing token
                self._fencing_token = await self._redis.incr(self.token_key)
                self._is_leader = True
                self._leader_since = datetime.now(timezone.utc)
                
                # Store leader info
                await self._redis.hset(
                    self.info_key,
                    mapping={
                        "instance_id": self.instance_id,
                        "hostname": self.hostname,
                        "node_id": self.node_id,
                        "acquired_at": self._leader_since.isoformat(),
                        "fencing_token": str(self._fencing_token),
                    },
                )
                
                logger.info(
                    "leader_acquired",
                    node_id=self.node_id,
                    fencing_token=self._fencing_token,
                )
                
                # Call callback
                if self.on_become_leader:
                    try:
                        self.on_become_leader()
                    except Exception as e:
                        logger.error("on_become_leader_callback_failed", error=str(e))
                
                return True
            
            return False
        
        except Exception as e:
            logger.error("leader_acquisition_failed", error=str(e))
            return False
    
    async def _renew_leadership(self) -> bool:
        """Renew leadership by refreshing the TTL.
        
        Returns:
            True if renewal was successful.
        """
        if not self._redis or not self._is_leader:
            return False
        
        try:
            # Check that we still own the lock
            current_holder = await self._redis.get(self.lock_key)
            
            if current_holder and current_holder.decode() == self.node_id:
                # Refresh TTL
                await self._redis.expire(self.lock_key, self.lease_ttl)
                
                # Update heartbeat time in info
                await self._redis.hset(
                    self.info_key,
                    "last_heartbeat",
                    datetime.now(timezone.utc).isoformat(),
                )
                
                logger.debug("leader_renewed", node_id=self.node_id)
                return True
            else:
                # We lost leadership (someone else has the lock)
                await self._handle_leadership_lost()
                return False
        
        except Exception as e:
            logger.error("leader_renewal_failed", error=str(e))
            return False
    
    async def _release_leadership(self) -> None:
        """Release leadership gracefully."""
        if not self._redis or not self._is_leader:
            return
        
        try:
            # Only delete if we still own the lock
            current_holder = await self._redis.get(self.lock_key)
            
            if current_holder and current_holder.decode() == self.node_id:
                await self._redis.delete(self.lock_key)
                logger.info("leader_released", node_id=self.node_id)
        
        except Exception as e:
            logger.error("leader_release_failed", error=str(e))
        
        self._is_leader = False
        self._leader_since = None
    
    async def _handle_leadership_lost(self) -> None:
        """Handle losing leadership."""
        if not self._is_leader:
            return
        
        self._is_leader = False
        self._leader_since = None
        
        logger.warning("leader_lost", node_id=self.node_id)
        
        # Call callback
        if self.on_lose_leadership:
            try:
                self.on_lose_leadership()
            except Exception as e:
                logger.error("on_lose_leadership_callback_failed", error=str(e))
    
    async def _heartbeat_loop(self) -> None:
        """Main heartbeat loop for maintaining or acquiring leadership."""
        while self._running:
            try:
                if self._is_leader:
                    # Renew our leadership
                    await self._renew_leadership()
                else:
                    # Try to become leader
                    await self._try_acquire_leadership()
                
                # Wait for next heartbeat
                await asyncio.sleep(self.heartbeat_interval)
            
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("heartbeat_loop_error", error=str(e))
                await asyncio.sleep(self.heartbeat_interval)
    
    async def get_leader_info(self) -> Optional[LeaderInfo]:
        """Get information about the current leader.
        
        Returns:
            LeaderInfo if there is a leader, None otherwise.
        """
        # In single-instance mode, return self info
        if self._single_instance_mode:
            if not self._is_leader:
                return None
            return LeaderInfo(
                instance_id=self.instance_id,
                hostname=self.hostname,
                acquired_at=self._leader_since or datetime.now(timezone.utc),
                last_heartbeat=datetime.now(timezone.utc),
                fencing_token=self._fencing_token,
            )
        
        if not self._redis:
            return None
        
        try:
            info = await self._redis.hgetall(self.info_key)
            
            if not info:
                return None
            
            return LeaderInfo(
                instance_id=info.get(b"instance_id", b"").decode(),
                hostname=info.get(b"hostname", b"").decode(),
                acquired_at=datetime.fromisoformat(info.get(b"acquired_at", b"").decode()),
                last_heartbeat=datetime.fromisoformat(info.get(b"last_heartbeat", info.get(b"acquired_at", b"")).decode()),
                fencing_token=int(info.get(b"fencing_token", b"0")),
            )
        
        except Exception as e:
            logger.error("get_leader_info_failed", error=str(e))
            return None
    
    async def wait_for_leadership(self, timeout_seconds: Optional[float] = None) -> bool:
        """Wait until this instance becomes the leader.
        
        Args:
            timeout_seconds: Maximum time to wait (None = wait forever).
        
        Returns:
            True if leadership was acquired, False if timed out.
        """
        start = time.time()
        
        while self._running:
            if self._is_leader:
                return True
            
            if timeout_seconds is not None:
                elapsed = time.time() - start
                if elapsed >= timeout_seconds:
                    return False
            
            await asyncio.sleep(1)
        
        return False
    
    async def __aenter__(self) -> "LeaderElection":
        """Context manager entry - start leader election."""
        await self.start()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - stop leader election."""
        await self.stop()


class LeaderAwareService:
    """Base class for services that need leader election.
    
    Subclass this and implement the leader_work() and standby_work()
    methods to create a high-availability service.
    
    For Railway/PaaS environments without Redis, the service runs in
    single-instance mode where it is always the leader.
    
    Usage:
        class TradingService(LeaderAwareService):
            async def leader_work(self):
                await self.execute_trades()
            
            async def standby_work(self):
                await self.sync_state_from_leader()
        
        service = TradingService("trading")
        await service.run()
    """
    
    def __init__(
        self,
        service_name: str,
        redis_url: Optional[str] = None,
        work_interval_seconds: float = 5.0,
    ):
        """Initialize leader-aware service.
        
        Args:
            service_name: Name of the service.
            redis_url: Redis connection URL (optional - falls back to single-instance mode).
            work_interval_seconds: Interval between work cycles.
        """
        self.service_name = service_name
        self.work_interval = work_interval_seconds
        
        self.leader_election = LeaderElection(
            service_name=service_name,
            redis_url=redis_url,
            on_become_leader=self._on_become_leader,
            on_lose_leadership=self._on_lose_leadership,
        )
        
        self._running = False
    
    def _on_become_leader(self) -> None:
        """Called when this instance becomes leader."""
        logger.info("service_became_leader", service=self.service_name)
    
    def _on_lose_leadership(self) -> None:
        """Called when this instance loses leadership."""
        logger.warning("service_lost_leadership", service=self.service_name)
    
    async def leader_work(self) -> None:
        """Work to do when this instance is the leader.
        
        Override this method in subclasses.
        """
        raise NotImplementedError
    
    async def standby_work(self) -> None:
        """Work to do when this instance is in standby mode.
        
        Override this method in subclasses. Default is to do nothing.
        """
        pass
    
    async def run(self) -> None:
        """Run the service with leader election."""
        self._running = True
        
        async with self.leader_election:
            while self._running:
                try:
                    if self.leader_election.is_leader:
                        await self.leader_work()
                    else:
                        await self.standby_work()
                    
                    await asyncio.sleep(self.work_interval)
                
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error(
                        "service_work_error",
                        service=self.service_name,
                        is_leader=self.leader_election.is_leader,
                        error=str(e),
                    )
                    await asyncio.sleep(self.work_interval)
        
        self._running = False
    
    async def stop(self) -> None:
        """Stop the service."""
        self._running = False
