"""
Health check utilities for trading loop and worker services.

Provides heartbeat file management for container health checks
and Kubernetes-style liveness/readiness probes.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class HeartbeatManager:
    """Manages heartbeat files for service health checking.
    
    Docker and Kubernetes can check these files to determine
    if a service is healthy and should be restarted.
    
    For Railway/PaaS environments with ephemeral storage, the heartbeat
    manager gracefully degrades to in-memory tracking when file operations fail.
    
    Usage:
        heartbeat = HeartbeatManager(
            service_name="trading-loop",
            heartbeat_dir="/app/state",
            max_age_seconds=300,  # 5 minutes
        )
        
        # In main loop:
        while running:
            await do_work()
            heartbeat.beat()
        
        # For health check (e.g., in Docker HEALTHCHECK):
        # python -c "from polytrader.orchestration.health import HeartbeatManager; exit(0 if HeartbeatManager.check_heartbeat('/app/state/trading-loop.heartbeat', 300) else 1)"
    """
    
    def __init__(
        self,
        service_name: str,
        heartbeat_dir: str = "/app/state",
        max_age_seconds: int = 300,
    ):
        """Initialize heartbeat manager.
        
        Args:
            service_name: Name of the service (used in filename).
            heartbeat_dir: Directory for heartbeat files.
            max_age_seconds: Maximum age of heartbeat before unhealthy.
        """
        self.service_name = service_name
        self.heartbeat_dir = Path(heartbeat_dir)
        self.max_age_seconds = max_age_seconds
        self.heartbeat_file = self.heartbeat_dir / f"{service_name}.heartbeat"
        
        # State tracking
        self._last_beat: Optional[datetime] = None
        self._cycle_count: int = 0
        self._error_count: int = 0
        self._last_error: Optional[str] = None
        
        # Check if file heartbeat is supported (may not be on Railway/PaaS)
        self._use_file_heartbeat = self._check_file_writeable()
        if not self._use_file_heartbeat:
            logger.info(
                "heartbeat_file_disabled",
                service=service_name,
                reason="directory_not_writeable",
                note="Using in-memory tracking only (normal for Railway/PaaS)"
            )
    
    def _check_file_writeable(self) -> bool:
        """Check if heartbeat directory is writeable.
        
        Railway and other PaaS environments may have ephemeral or read-only
        filesystem. This method gracefully detects and handles that case.
        
        Returns:
            True if file operations are available, False otherwise.
        """
        try:
            self.heartbeat_dir.mkdir(parents=True, exist_ok=True)
            test_file = self.heartbeat_dir / ".write_test"
            test_file.write_text("test")
            test_file.unlink()
            return True
        except (OSError, PermissionError, IOError) as e:
            logger.debug(
                "heartbeat_directory_not_writeable",
                dir=str(self.heartbeat_dir),
                error=str(e)
            )
            return False
    
    def beat(
        self,
        cycle_duration_seconds: Optional[float] = None,
        metadata: Optional[dict] = None,
    ) -> None:
        """Record a heartbeat.
        
        Call this at the end of each successful cycle.
        
        Args:
            cycle_duration_seconds: Optional duration of last cycle.
            metadata: Optional additional metadata to include.
        """
        now = datetime.now(timezone.utc)
        self._last_beat = now
        self._cycle_count += 1
        
        # Build heartbeat data
        data = {
            "service": self.service_name,
            "timestamp": now.isoformat() + "Z",
            "unix_timestamp": time.time(),
            "cycle_count": self._cycle_count,
            "error_count": self._error_count,
            "status": "healthy",
        }
        
        if cycle_duration_seconds is not None:
            data["last_cycle_duration_seconds"] = cycle_duration_seconds
        
        if self._last_error:
            data["last_error"] = self._last_error
        
        if metadata:
            data.update(metadata)
        
        # Skip file operations if not supported (Railway/PaaS)
        if not self._use_file_heartbeat:
            return
        
        # Write heartbeat file atomically
        temp_file = self.heartbeat_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w") as f:
                json.dump(data, f)
            temp_file.rename(self.heartbeat_file)
        except Exception as e:
            logger.warning("heartbeat_write_failed", error=str(e))
            # Disable file heartbeat on repeated failures
            self._use_file_heartbeat = False
            # Try to clean up temp file
            try:
                temp_file.unlink(missing_ok=True)
            except (OSError, PermissionError) as cleanup_err:
                logger.debug("temp_file_cleanup_failed", error=str(cleanup_err))
    
    def record_error(self, error: str) -> None:
        """Record an error (but service is still running).
        
        Args:
            error: Error description.
        """
        self._error_count += 1
        self._last_error = error
    
    def mark_unhealthy(self, reason: str) -> None:
        """Mark service as unhealthy.
        
        Args:
            reason: Reason for unhealthy state.
        """
        now = datetime.now(timezone.utc)
        data = {
            "service": self.service_name,
            "timestamp": now.isoformat() + "Z",
            "unix_timestamp": time.time(),
            "status": "unhealthy",
            "reason": reason,
        }
        
        # Skip file operations if not supported (Railway/PaaS)
        if not self._use_file_heartbeat:
            logger.warning(
                "service_unhealthy",
                service=self.service_name,
                reason=reason,
                note="File heartbeat disabled (PaaS environment)"
            )
            return
        
        try:
            with open(self.heartbeat_file, "w") as f:
                json.dump(data, f)
        except Exception as e:
            logger.error("heartbeat_unhealthy_write_failed", error=str(e))
    
    def remove(self) -> None:
        """Remove heartbeat file (on shutdown)."""
        # Skip file operations if not supported (Railway/PaaS)
        if not self._use_file_heartbeat:
            return
        
        try:
            self.heartbeat_file.unlink(missing_ok=True)
        except Exception as e:
            logger.warning("heartbeat_remove_failed", error=str(e))
    
    def is_file_heartbeat_enabled(self) -> bool:
        """Check if file-based heartbeat is enabled.
        
        Returns:
            True if file heartbeat is available, False for PaaS environments.
        """
        return self._use_file_heartbeat
    
    def get_in_memory_status(self) -> dict:
        """Get in-memory heartbeat status (works on Railway/PaaS).
        
        Returns:
            Status dictionary with health information.
        """
        now = time.time()
        age_seconds = None
        if self._last_beat:
            age_seconds = now - self._last_beat.timestamp()
        
        healthy = (
            self._last_beat is not None and 
            age_seconds is not None and
            age_seconds < self.max_age_seconds
        )
        
        return {
            "service": self.service_name,
            "healthy": healthy,
            "last_beat": self._last_beat.isoformat() + "Z" if self._last_beat else None,
            "age_seconds": age_seconds,
            "cycle_count": self._cycle_count,
            "error_count": self._error_count,
            "file_heartbeat_enabled": self._use_file_heartbeat,
        }
    
    @staticmethod
    def check_heartbeat(
        heartbeat_file: str,
        max_age_seconds: int = 300,
    ) -> bool:
        """Check if a heartbeat file indicates healthy service.
        
        This is a static method for use in health check scripts.
        
        Args:
            heartbeat_file: Path to heartbeat file.
            max_age_seconds: Maximum allowed age.
        
        Returns:
            True if service is healthy, False otherwise.
        """
        path = Path(heartbeat_file)
        
        if not path.exists():
            return False
        
        try:
            # Check file age first (fast check)
            file_age = time.time() - path.stat().st_mtime
            if file_age > max_age_seconds:
                return False
            
            # Read and validate content
            with open(path) as f:
                data = json.load(f)
            
            # Check status field if present
            if data.get("status") == "unhealthy":
                return False
            
            # Check timestamp if present (more accurate than file mtime)
            if "unix_timestamp" in data:
                age = time.time() - data["unix_timestamp"]
                if age > max_age_seconds:
                    return False
            
            return True
        
        except (json.JSONDecodeError, IOError, OSError, KeyError) as e:
            logger.debug("heartbeat_check_failed", heartbeat_file=heartbeat_file, error=str(e))
            return False
    
    @staticmethod
    def get_heartbeat_status(heartbeat_file: str) -> dict:
        """Get detailed heartbeat status.
        
        Args:
            heartbeat_file: Path to heartbeat file.
        
        Returns:
            Status dictionary with health information.
        """
        path = Path(heartbeat_file)
        
        if not path.exists():
            return {
                "healthy": False,
                "reason": "Heartbeat file not found",
            }
        
        try:
            with open(path) as f:
                data = json.load(f)
            
            file_age = time.time() - path.stat().st_mtime
            
            return {
                "healthy": data.get("status") != "unhealthy" and file_age < 300,
                "data": data,
                "file_age_seconds": file_age,
            }
        
        except Exception as e:
            return {
                "healthy": False,
                "reason": f"Failed to read heartbeat: {e}",
            }


# Convenience function for Docker health checks
def check_trading_loop_health() -> bool:
    """Check trading loop health (for Docker HEALTHCHECK).
    
    Returns:
        True if healthy, False otherwise.
    """
    heartbeat_file = os.environ.get(
        "HEARTBEAT_FILE",
        "/app/state/trading-loop.heartbeat"
    )
    max_age = int(os.environ.get("HEARTBEAT_MAX_AGE", "300"))
    
    return HeartbeatManager.check_heartbeat(heartbeat_file, max_age)


def check_data_collection_health() -> bool:
    """Check data collection health (for Docker HEALTHCHECK).
    
    Returns:
        True if healthy, False otherwise.
    """
    heartbeat_file = os.environ.get(
        "HEARTBEAT_FILE",
        "/app/state/data-collection.heartbeat"
    )
    max_age = int(os.environ.get("HEARTBEAT_MAX_AGE", "600"))
    
    return HeartbeatManager.check_heartbeat(heartbeat_file, max_age)


if __name__ == "__main__":
    # CLI for health checks
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python -m polytrader.orchestration.health <service>")
        print("Services: trading-loop, data-collection")
        sys.exit(1)
    
    service = sys.argv[1]
    
    if service == "trading-loop":
        healthy = check_trading_loop_health()
    elif service == "data-collection":
        healthy = check_data_collection_health()
    else:
        heartbeat_file = f"/app/state/{service}.heartbeat"
        healthy = HeartbeatManager.check_heartbeat(heartbeat_file)
    
    sys.exit(0 if healthy else 1)
