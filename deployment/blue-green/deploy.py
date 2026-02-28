#!/usr/bin/env python3
"""
Blue-Green Deployment Script for Polytrader.

Implements zero-downtime deployments using blue-green strategy:
1. Deploy new version to inactive environment (blue or green)
2. Run health checks and smoke tests
3. Switch traffic to new environment
4. Keep old environment for quick rollback

Usage:
    # Deploy new version
    python deploy.py deploy --image polytrader:v2.0.0
    
    # Rollback to previous version
    python deploy.py rollback
    
    # Show current status
    python deploy.py status

Environment Variables:
    DEPLOY_STRATEGY: blue-green, canary, or rolling (default: blue-green)
    DOCKER_COMPOSE_FILE: Path to docker-compose file
    HEALTH_CHECK_URL: URL to check for health (default: http://localhost:8000/health/live)
    HEALTH_CHECK_TIMEOUT: Timeout for health checks (default: 300)
"""

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


class DeploymentSlot(str, Enum):
    """Deployment slot identifier."""
    BLUE = "blue"
    GREEN = "green"


class DeploymentStrategy(str, Enum):
    """Deployment strategy."""
    BLUE_GREEN = "blue-green"
    CANARY = "canary"
    ROLLING = "rolling"


@dataclass
class DeploymentState:
    """Current deployment state."""
    active_slot: DeploymentSlot
    blue_version: Optional[str]
    green_version: Optional[str]
    last_deploy: Optional[datetime]
    last_rollback: Optional[datetime]


class BlueGreenDeployer:
    """Manages blue-green deployments for Polytrader."""
    
    def __init__(
        self,
        state_file: str = ".deployment_state.json",
        compose_file: str = "docker-compose.yml",
        health_check_url: str = "http://localhost:8000/health/live",
        health_check_timeout: int = 300,
    ):
        """Initialize deployer.
        
        Args:
            state_file: Path to deployment state file.
            compose_file: Path to docker-compose file.
            health_check_url: URL for health checks.
            health_check_timeout: Timeout for health checks in seconds.
        """
        self.state_file = Path(state_file)
        self.compose_file = Path(compose_file)
        self.health_check_url = health_check_url
        self.health_check_timeout = health_check_timeout
        
        # Load or initialize state
        self.state = self._load_state()
    
    def _load_state(self) -> DeploymentState:
        """Load deployment state from file."""
        if self.state_file.exists():
            try:
                with open(self.state_file) as f:
                    data = json.load(f)
                return DeploymentState(
                    active_slot=DeploymentSlot(data.get("active_slot", "blue")),
                    blue_version=data.get("blue_version"),
                    green_version=data.get("green_version"),
                    last_deploy=datetime.fromisoformat(data["last_deploy"]) if data.get("last_deploy") else None,
                    last_rollback=datetime.fromisoformat(data["last_rollback"]) if data.get("last_rollback") else None,
                )
            except Exception as e:
                print(f"Warning: Failed to load state: {e}")
        
        return DeploymentState(
            active_slot=DeploymentSlot.BLUE,
            blue_version=None,
            green_version=None,
            last_deploy=None,
            last_rollback=None,
        )
    
    def _save_state(self) -> None:
        """Save deployment state to file."""
        data = {
            "active_slot": self.state.active_slot.value,
            "blue_version": self.state.blue_version,
            "green_version": self.state.green_version,
            "last_deploy": self.state.last_deploy.isoformat() if self.state.last_deploy else None,
            "last_rollback": self.state.last_rollback.isoformat() if self.state.last_rollback else None,
        }
        with open(self.state_file, "w") as f:
            json.dump(data, f, indent=2)
    
    def _get_inactive_slot(self) -> DeploymentSlot:
        """Get the inactive deployment slot."""
        return DeploymentSlot.GREEN if self.state.active_slot == DeploymentSlot.BLUE else DeploymentSlot.BLUE
    
    def _run_command(self, cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
        """Run a shell command."""
        print(f"  $ {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"  ERROR: {result.stderr}")
            raise RuntimeError(f"Command failed: {' '.join(cmd)}")
        return result
    
    def _health_check(self, timeout: int = 300) -> bool:
        """Wait for service to become healthy.
        
        Args:
            timeout: Maximum time to wait in seconds.
        
        Returns:
            True if healthy, False if timeout.
        """
        if not HAS_HTTPX:
            print("Warning: httpx not installed, skipping health check")
            return True
        
        print(f"Waiting for health check at {self.health_check_url}...")
        start = time.time()
        
        while time.time() - start < timeout:
            try:
                response = httpx.get(self.health_check_url, timeout=5.0)
                if response.status_code == 200:
                    data = response.json()
                    if data.get("alive", True):
                        print("  Health check passed!")
                        return True
            except Exception:
                pass
            
            elapsed = int(time.time() - start)
            print(f"  Waiting... ({elapsed}s / {timeout}s)")
            time.sleep(5)
        
        print("  Health check timed out!")
        return False
    
    def _run_smoke_tests(self) -> bool:
        """Run smoke tests against the new deployment.
        
        Returns:
            True if tests pass.
        """
        print("Running smoke tests...")
        
        if not HAS_HTTPX:
            print("  Skipping (httpx not installed)")
            return True
        
        tests = [
            ("Health endpoint", f"{self.health_check_url.rsplit('/', 2)[0]}/health/"),
            ("Ready endpoint", f"{self.health_check_url.rsplit('/', 2)[0]}/health/ready"),
        ]
        
        for name, url in tests:
            try:
                response = httpx.get(url, timeout=10.0)
                if response.status_code == 200:
                    print(f"  {name}: PASS")
                else:
                    print(f"  {name}: FAIL (status {response.status_code})")
                    return False
            except Exception as e:
                print(f"  {name}: FAIL ({e})")
                return False
        
        return True
    
    def deploy(self, image: str, skip_tests: bool = False) -> bool:
        """Deploy a new version using blue-green strategy.
        
        Args:
            image: Docker image to deploy (e.g., polytrader:v2.0.0)
            skip_tests: Skip smoke tests after deployment.
        
        Returns:
            True if deployment succeeded.
        """
        inactive_slot = self._get_inactive_slot()
        print(f"\n{'='*60}")
        print(f"Blue-Green Deployment")
        print(f"{'='*60}")
        print(f"Current active: {self.state.active_slot.value}")
        print(f"Deploying to:   {inactive_slot.value}")
        print(f"Image:          {image}")
        print(f"{'='*60}\n")
        
        # Step 1: Update docker-compose with new image
        print("Step 1: Updating configuration...")
        # In a real deployment, you'd have separate compose files for blue/green
        # For simplicity, we'll use environment variables
        os.environ[f"POLYTRADER_IMAGE_{inactive_slot.value.upper()}"] = image
        
        # Step 2: Start the inactive slot services
        print(f"\nStep 2: Starting {inactive_slot.value} services...")
        services = [f"api-{inactive_slot.value}", f"trading-{inactive_slot.value}"]
        
        try:
            self._run_command([
                "docker-compose", "-f", str(self.compose_file),
                "up", "-d", "--no-deps", *services,
            ])
        except RuntimeError:
            print("Failed to start services!")
            return False
        
        # Step 3: Wait for health
        print(f"\nStep 3: Waiting for {inactive_slot.value} to become healthy...")
        port = 8001 if inactive_slot == DeploymentSlot.GREEN else 8000
        health_url = f"http://localhost:{port}/health/live"
        
        if not self._health_check():
            print("Health check failed! Rolling back...")
            self._run_command([
                "docker-compose", "-f", str(self.compose_file),
                "stop", *services,
            ], check=False)
            return False
        
        # Step 4: Run smoke tests
        if not skip_tests:
            print(f"\nStep 4: Running smoke tests...")
            if not self._run_smoke_tests():
                print("Smoke tests failed! Rolling back...")
                self._run_command([
                    "docker-compose", "-f", str(self.compose_file),
                    "stop", *services,
                ], check=False)
                return False
        
        # Step 5: Switch traffic
        print(f"\nStep 5: Switching traffic to {inactive_slot.value}...")
        # In production, this would update a load balancer or DNS
        # For Docker, we can use nginx or traefik labels
        
        # Update state
        old_slot = self.state.active_slot
        self.state.active_slot = inactive_slot
        if inactive_slot == DeploymentSlot.BLUE:
            self.state.blue_version = image
        else:
            self.state.green_version = image
        self.state.last_deploy = datetime.now(timezone.utc)
        self._save_state()
        
        # Step 6: Stop old services (optional, for resource savings)
        print(f"\nStep 6: Stopping old {old_slot.value} services...")
        old_services = [f"api-{old_slot.value}", f"trading-{old_slot.value}"]
        self._run_command([
            "docker-compose", "-f", str(self.compose_file),
            "stop", *old_services,
        ], check=False)
        
        print(f"\n{'='*60}")
        print(f"Deployment SUCCESSFUL!")
        print(f"Active slot: {self.state.active_slot.value}")
        print(f"Version: {image}")
        print(f"{'='*60}\n")
        
        return True
    
    def rollback(self) -> bool:
        """Rollback to the previous deployment slot.
        
        Returns:
            True if rollback succeeded.
        """
        inactive_slot = self._get_inactive_slot()
        inactive_version = (
            self.state.blue_version if inactive_slot == DeploymentSlot.BLUE
            else self.state.green_version
        )
        
        if not inactive_version:
            print("No previous version to rollback to!")
            return False
        
        print(f"\n{'='*60}")
        print(f"Rollback")
        print(f"{'='*60}")
        print(f"Current active: {self.state.active_slot.value}")
        print(f"Rolling back to: {inactive_slot.value} ({inactive_version})")
        print(f"{'='*60}\n")
        
        # Start inactive slot
        print(f"Starting {inactive_slot.value} services...")
        services = [f"api-{inactive_slot.value}", f"trading-{inactive_slot.value}"]
        
        try:
            self._run_command([
                "docker-compose", "-f", str(self.compose_file),
                "up", "-d", "--no-deps", *services,
            ])
        except RuntimeError:
            print("Failed to start services!")
            return False
        
        # Wait for health
        if not self._health_check(timeout=120):
            print("Health check failed!")
            return False
        
        # Switch traffic
        old_slot = self.state.active_slot
        self.state.active_slot = inactive_slot
        self.state.last_rollback = datetime.now(timezone.utc)
        self._save_state()
        
        # Stop old slot
        old_services = [f"api-{old_slot.value}", f"trading-{old_slot.value}"]
        self._run_command([
            "docker-compose", "-f", str(self.compose_file),
            "stop", *old_services,
        ], check=False)
        
        print(f"\n{'='*60}")
        print(f"Rollback SUCCESSFUL!")
        print(f"Active slot: {self.state.active_slot.value}")
        print(f"Version: {inactive_version}")
        print(f"{'='*60}\n")
        
        return True
    
    def status(self) -> None:
        """Print current deployment status."""
        print(f"\n{'='*60}")
        print(f"Deployment Status")
        print(f"{'='*60}")
        print(f"Active slot:    {self.state.active_slot.value}")
        print(f"Blue version:   {self.state.blue_version or 'not deployed'}")
        print(f"Green version:  {self.state.green_version or 'not deployed'}")
        print(f"Last deploy:    {self.state.last_deploy or 'never'}")
        print(f"Last rollback:  {self.state.last_rollback or 'never'}")
        print(f"{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(description="Blue-Green Deployment for Polytrader")
    
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # Deploy command
    deploy_parser = subparsers.add_parser("deploy", help="Deploy a new version")
    deploy_parser.add_argument("--image", "-i", required=True, help="Docker image to deploy")
    deploy_parser.add_argument("--skip-tests", action="store_true", help="Skip smoke tests")
    
    # Rollback command
    subparsers.add_parser("rollback", help="Rollback to previous version")
    
    # Status command
    subparsers.add_parser("status", help="Show deployment status")
    
    args = parser.parse_args()
    
    deployer = BlueGreenDeployer(
        state_file=os.environ.get("DEPLOYMENT_STATE_FILE", ".deployment_state.json"),
        compose_file=os.environ.get("DOCKER_COMPOSE_FILE", "docker-compose.yml"),
        health_check_url=os.environ.get("HEALTH_CHECK_URL", "http://localhost:8000/health/live"),
        health_check_timeout=int(os.environ.get("HEALTH_CHECK_TIMEOUT", "300")),
    )
    
    if args.command == "deploy":
        success = deployer.deploy(args.image, skip_tests=args.skip_tests)
        sys.exit(0 if success else 1)
    
    elif args.command == "rollback":
        success = deployer.rollback()
        sys.exit(0 if success else 1)
    
    elif args.command == "status":
        deployer.status()


if __name__ == "__main__":
    main()
