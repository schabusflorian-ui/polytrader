"""
Alert delivery service for external notification channels.

Delivers alerts from the database to:
- Slack webhooks
- Email (SendGrid/AWS SES)
- PagerDuty/Opsgenie (optional)

Features:
- Rate limiting and deduplication
- Priority-based routing
- Retry with exponential backoff
- Alert aggregation for high-volume scenarios
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Optional
from urllib.parse import urljoin

import aiohttp

if TYPE_CHECKING:
    from polytrader.data.storage import Database
    from polytrader.data.storage.models import AlertModel

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

_alert_delivery_service: Optional["AlertDeliveryService"] = None


@dataclass
class AlertDeliveryConfig:
    """Configuration for alert delivery."""

    # Slack configuration
    slack_enabled: bool = False
    slack_webhook_url: Optional[str] = None
    slack_channel: str = "#alerts"
    slack_username: str = "Polytrader Alerts"
    slack_icon_emoji: str = ":robot_face:"

    # Email configuration
    email_enabled: bool = False
    email_provider: str = "sendgrid"  # 'sendgrid' or 'ses'
    email_api_key: Optional[str] = None
    email_from: str = "alerts@polytrader.com"
    email_to: list[str] = None

    # PagerDuty configuration (optional)
    pagerduty_enabled: bool = False
    pagerduty_integration_key: Optional[str] = None

    # Rate limiting
    max_alerts_per_minute: int = 10
    deduplication_window_seconds: int = 300  # 5 minutes

    # Routing rules
    critical_channels: list[str] = None  # ['slack', 'email', 'pagerduty']
    warning_channels: list[str] = None  # ['slack']
    info_channels: list[str] = None  # ['slack']

    def __post_init__(self):
        if self.email_to is None:
            self.email_to = []
        if self.critical_channels is None:
            self.critical_channels = ['slack', 'email']
        if self.warning_channels is None:
            self.warning_channels = ['slack']
        if self.info_channels is None:
            self.info_channels = []


class AlertDeliveryService:
    """Service for delivering alerts to external channels."""

    def __init__(
        self,
        database: Optional["Database"] = None,
        config: Optional[AlertDeliveryConfig] = None,
    ):
        """Initialize alert delivery service.

        Args:
            database: Database instance (uses global if None).
            config: Alert delivery configuration.
        """
        self._database = database  # Store without initializing
        self.config = config or self._load_config_from_settings()

        # Rate limiting state
        self._alert_timestamps: list[datetime] = []
        self._deduplication_cache: dict[str, datetime] = {}

        # Delivery statistics
        self._stats = defaultdict(int)

        # Log initialization
        logger.info(
            "alert_delivery_service_initialized",
            slack_enabled=self.config.slack_enabled,
            email_enabled=self.config.email_enabled,
            pagerduty_enabled=self.config.pagerduty_enabled,
        )

    @property
    def database(self) -> "Database":
        """Get database instance (lazy initialization)."""
        if self._database is None:
            from polytrader.data.storage import get_database
            self._database = get_database()
        return self._database

    def _load_config_from_settings(self) -> AlertDeliveryConfig:
        """Load configuration from settings.

        Returns:
            AlertDeliveryConfig loaded from environment.
        """
        settings = get_settings()

        return AlertDeliveryConfig(
            # Slack from environment
            slack_enabled=settings.slack_alerts_enabled if hasattr(settings, 'slack_alerts_enabled') else False,
            slack_webhook_url=settings.slack_webhook_url if hasattr(settings, 'slack_webhook_url') else None,

            # Email from environment
            email_enabled=settings.email_alerts_enabled if hasattr(settings, 'email_alerts_enabled') else False,
            email_api_key=settings.sendgrid_api_key if hasattr(settings, 'sendgrid_api_key') else None,
            email_to=settings.alert_email_recipients.split(',') if hasattr(settings, 'alert_email_recipients') else [],

            # PagerDuty from environment
            pagerduty_enabled=settings.pagerduty_enabled if hasattr(settings, 'pagerduty_enabled') else False,
            pagerduty_integration_key=settings.pagerduty_integration_key if hasattr(settings, 'pagerduty_integration_key') else None,
        )

    async def deliver_alert(self, alert: "AlertDTO") -> dict[str, bool]:
        """Deliver alert to configured channels.

        Args:
            alert: Alert DTO to deliver.

        Returns:
            Dictionary of channel: success status.
        """
        # Check rate limits
        if not self._check_rate_limit():
            logger.warning(
                "alert_delivery_rate_limited",
                alert_id=alert.id,
                severity=alert.severity,
            )
            self._stats["rate_limited"] += 1
            return {}

        # Check deduplication
        if self._is_duplicate(alert):
            logger.debug(
                "alert_deduplicated",
                alert_id=alert.id,
                severity=alert.severity,
                title=alert.title,
            )
            self._stats["deduplicated"] += 1
            return {}

        # Determine target channels
        channels = self._get_target_channels(alert.severity)

        results = {}

        # Deliver to each channel
        for channel in channels:
            try:
                if channel == 'slack' and self.config.slack_enabled:
                    success = await self._deliver_to_slack(alert)
                    results['slack'] = success

                elif channel == 'email' and self.config.email_enabled:
                    success = await self._deliver_to_email(alert)
                    results['email'] = success

                elif channel == 'pagerduty' and self.config.pagerduty_enabled:
                    success = await self._deliver_to_pagerduty(alert)
                    results['pagerduty'] = success

            except Exception as e:
                logger.error(
                    "alert_delivery_failed",
                    channel=channel,
                    alert_id=alert.id,
                    error=str(e),
                )
                results[channel] = False
                self._stats[f"{channel}_failed"] += 1

        # Update stats
        if any(results.values()):
            self._stats["delivered"] += 1

        return results

    async def deliver_pending_alerts(self) -> dict:
        """Deliver all pending (undelivered) alerts from the database (async-safe).

        This method wraps the synchronous database query in asyncio.to_thread()
        to prevent blocking the event loop.

        This method should be called periodically by a background task.

        Returns:
            Dictionary with statistics: {delivered: int, failed: int, skipped: int}
        """
        import asyncio

        stats = {"delivered": 0, "failed": 0, "skipped": 0}

        try:
            # Get undelivered alerts (async-safe via thread wrapper)
            undelivered_alerts = await asyncio.to_thread(
                self._get_undelivered_alerts_sync
            )

            for alert in undelivered_alerts:
                try:
                    results = await self.deliver_alert(alert)

                    if any(results.values()):
                        stats["delivered"] += 1
                        logger.debug("alert_delivered", alert_id=alert.id, channels=list(results.keys()))
                    elif results:  # Attempted but all failed
                        stats["failed"] += 1
                    else:  # Skipped (rate limited or deduplicated)
                        stats["skipped"] += 1

                except Exception as e:
                    logger.error(
                        "alert_delivery_exception",
                        alert_id=alert.id,
                        error=str(e),
                        exc_info=True
                    )
                    stats["failed"] += 1

            if stats["delivered"] > 0 or stats["failed"] > 0:
                logger.info(
                    "alert_delivery_batch_completed",
                    delivered=stats["delivered"],
                    failed=stats["failed"],
                    skipped=stats["skipped"]
                )

        except Exception as e:
            logger.error("alert_delivery_batch_failed", error=str(e), exc_info=True)

        return stats

    def _get_undelivered_alerts_sync(self) -> list["AlertDTO"]:
        """Get undelivered alerts from database (sync helper for async wrapper).

        This method is called via asyncio.to_thread() to prevent blocking
        the event loop in deliver_pending_alerts().

        CRITICAL: Returns AlertDTOs instead of AlertModel instances to prevent
        DetachedInstanceError when accessed in async context.

        Returns:
            List of undelivered AlertDTOs.
        """
        from polytrader.data.storage.repositories import AlertRepository
        from polytrader.observability.alerts import AlertDTO

        with self.database.session() as session:
            alert_repo = AlertRepository(session)

            # Get unacknowledged alerts from last 24 hours
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=24)
            alerts = alert_repo.get_unacknowledged_since(
                since=cutoff_time,
                limit=100  # Process max 100 alerts per batch
            )

            # Convert to DTOs BEFORE session closes (prevents DetachedInstanceError)
            return [AlertDTO.from_model(alert) for alert in alerts]

    def _check_rate_limit(self) -> bool:
        """Check if rate limit allows sending.

        Returns:
            True if within rate limit.
        """
        now = datetime.now(timezone.utc)
        minute_ago = now - timedelta(minutes=1)

        # Remove old timestamps
        self._alert_timestamps = [
            ts for ts in self._alert_timestamps
            if ts > minute_ago
        ]

        # Check limit
        if len(self._alert_timestamps) >= self.config.max_alerts_per_minute:
            return False

        self._alert_timestamps.append(now)
        return True

    def _is_duplicate(self, alert: "AlertModel") -> bool:
        """Check if alert is a duplicate within deduplication window.

        Args:
            alert: Alert to check.

        Returns:
            True if alert is a duplicate.
        """
        # Generate deduplication key
        key_parts = [
            alert.severity,
            alert.title,
            alert.strategy_name or "",
            alert.component or "",
        ]
        key = hashlib.md5("|".join(key_parts).encode()).hexdigest()

        now = datetime.now(timezone.utc)

        # Clean old entries
        expired_keys = [
            k for k, ts in self._deduplication_cache.items()
            if now - ts > timedelta(seconds=self.config.deduplication_window_seconds)
        ]
        for k in expired_keys:
            del self._deduplication_cache[k]

        # Check if duplicate
        if key in self._deduplication_cache:
            return True

        self._deduplication_cache[key] = now
        return False

    def _get_target_channels(self, severity: str) -> list[str]:
        """Get target channels for alert severity.

        Args:
            severity: Alert severity (critical, warning, info).

        Returns:
            List of target channels.
        """
        severity_lower = severity.lower()

        if severity_lower == 'critical':
            return self.config.critical_channels
        elif severity_lower == 'warning':
            return self.config.warning_channels
        else:
            return self.config.info_channels

    async def _deliver_to_slack(self, alert: "AlertDTO") -> bool:
        """Deliver alert to Slack.

        Args:
            alert: Alert to deliver.

        Returns:
            True if delivery successful.
        """
        if not self.config.slack_webhook_url:
            logger.warning("slack_webhook_url_not_configured")
            return False

        # Map severity to color
        color_map = {
            'critical': '#FF0000',  # Red
            'warning': '#FFA500',   # Orange
            'info': '#36A64F',      # Green
        }
        color = color_map.get(alert.severity.lower(), '#808080')

        # Build Slack message
        payload = {
            "channel": self.config.slack_channel,
            "username": self.config.slack_username,
            "icon_emoji": self.config.slack_icon_emoji,
            "attachments": [
                {
                    "fallback": f"[{alert.severity.upper()}] {alert.title}",
                    "color": color,
                    "title": alert.title,
                    "text": alert.message,
                    "fields": [
                        {
                            "title": "Severity",
                            "value": alert.severity.upper(),
                            "short": True,
                        },
                        {
                            "title": "Strategy",
                            "value": alert.strategy_name or "N/A",
                            "short": True,
                        },
                        {
                            "title": "Component",
                            "value": alert.component or "N/A",
                            "short": True,
                        },
                        {
                            "title": "Alert Rule",
                            "value": alert.alert_rule or "N/A",
                            "short": True,
                        },
                    ],
                    "footer": "Polytrader Alerts",
                    "ts": int(alert.created_at.timestamp()) if alert.created_at else None,
                }
            ],
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.config.slack_webhook_url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    if response.status == 200:
                        logger.info(
                            "alert_delivered_to_slack",
                            alert_id=alert.id,
                            severity=alert.severity,
                        )
                        self._stats["slack_delivered"] += 1
                        return True
                    else:
                        logger.error(
                            "slack_delivery_failed",
                            alert_id=alert.id,
                            status=response.status,
                            response=await response.text(),
                        )
                        return False

        except Exception as e:
            logger.error(
                "slack_delivery_exception",
                alert_id=alert.id,
                error=str(e),
            )
            return False

    async def _deliver_to_email(self, alert: "AlertDTO") -> bool:
        """Deliver alert to email.

        Args:
            alert: Alert to deliver.

        Returns:
            True if delivery successful.
        """
        if not self.config.email_to:
            logger.warning("email_recipients_not_configured")
            return False

        # Build email content
        subject = f"[{alert.severity.upper()}] {alert.title}"

        html_content = f"""
        <html>
        <body>
            <h2 style="color: {'#FF0000' if alert.severity == 'critical' else '#FFA500' if alert.severity == 'warning' else '#36A64F'}">
                {alert.title}
            </h2>
            <p>{alert.message}</p>
            <hr>
            <p><strong>Severity:</strong> {alert.severity.upper()}</p>
            <p><strong>Strategy:</strong> {alert.strategy_name or 'N/A'}</p>
            <p><strong>Component:</strong> {alert.component or 'N/A'}</p>
            <p><strong>Alert Rule:</strong> {alert.alert_rule or 'N/A'}</p>
            <p><strong>Time:</strong> {alert.created_at}</p>
            <hr>
            <p><small>Polytrader Alerts</small></p>
        </body>
        </html>
        """

        # Deliver via configured provider
        if self.config.email_provider == 'sendgrid':
            return await self._deliver_via_sendgrid(subject, html_content)
        elif self.config.email_provider == 'ses':
            return await self._deliver_via_ses(subject, html_content)
        else:
            logger.error("unsupported_email_provider", provider=self.config.email_provider)
            return False

    async def _deliver_via_sendgrid(self, subject: str, html_content: str) -> bool:
        """Deliver email via SendGrid.

        Args:
            subject: Email subject.
            html_content: HTML email content.

        Returns:
            True if delivery successful.
        """
        if not self.config.email_api_key:
            logger.warning("sendgrid_api_key_not_configured")
            return False

        payload = {
            "personalizations": [
                {
                    "to": [{"email": email} for email in self.config.email_to],
                    "subject": subject,
                }
            ],
            "from": {"email": self.config.email_from},
            "content": [
                {
                    "type": "text/html",
                    "value": html_content,
                }
            ],
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://api.sendgrid.com/v3/mail/send",
                    headers={
                        "Authorization": f"Bearer {self.config.email_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    if response.status == 202:
                        logger.info("alert_delivered_via_sendgrid")
                        self._stats["email_delivered"] += 1
                        return True
                    else:
                        logger.error(
                            "sendgrid_delivery_failed",
                            status=response.status,
                            response=await response.text(),
                        )
                        return False

        except Exception as e:
            logger.error("sendgrid_delivery_exception", error=str(e))
            return False

    async def _deliver_via_ses(self, subject: str, html_content: str) -> bool:
        """Deliver email via AWS SES.

        Args:
            subject: Email subject.
            html_content: HTML email content.

        Returns:
            True if delivery successful.
        """
        # TODO: Implement AWS SES delivery using boto3
        logger.warning("aws_ses_not_yet_implemented")
        return False

    async def _deliver_to_pagerduty(self, alert: "AlertDTO") -> bool:
        """Deliver alert to PagerDuty.

        Args:
            alert: Alert to deliver.

        Returns:
            True if delivery successful.
        """
        if not self.config.pagerduty_integration_key:
            logger.warning("pagerduty_integration_key_not_configured")
            return False

        # Only send critical alerts to PagerDuty
        if alert.severity.lower() != 'critical':
            return True

        payload = {
            "routing_key": self.config.pagerduty_integration_key,
            "event_action": "trigger",
            "payload": {
                "summary": alert.title,
                "severity": "critical",
                "source": alert.component or "polytrader",
                "custom_details": {
                    "message": alert.message,
                    "strategy": alert.strategy_name or "N/A",
                    "alert_rule": alert.alert_rule or "N/A",
                },
            },
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://events.pagerduty.com/v2/enqueue",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    if response.status == 202:
                        logger.info("alert_delivered_to_pagerduty")
                        self._stats["pagerduty_delivered"] += 1
                        return True
                    else:
                        logger.error(
                            "pagerduty_delivery_failed",
                            status=response.status,
                            response=await response.text(),
                        )
                        return False

        except Exception as e:
            logger.error("pagerduty_delivery_exception", error=str(e))
            return False

    def get_stats(self) -> dict:
        """Get delivery statistics.

        Returns:
            Dictionary of delivery statistics.
        """
        return dict(self._stats)


def get_alert_delivery_service(database: Optional["Database"] = None) -> AlertDeliveryService:
    """Get or create global alert delivery service instance.

    Args:
        database: Database instance (optional, uses global if None).

    Returns:
        AlertDeliveryService instance.
    """
    global _alert_delivery_service
    if _alert_delivery_service is None:
        # Database will be lazily initialized when the service is used
        _alert_delivery_service = AlertDeliveryService(database=database)
    return _alert_delivery_service
