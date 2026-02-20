"""
OpenTelemetry distributed tracing setup.

Provides:
- OpenTelemetry integration for distributed tracing
- Trade context propagation (signal -> execution -> reconciliation)
- Correlation IDs for linking related operations
"""

import os
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

_tracer_provider: Optional[TracerProvider] = None
_tracing_enabled: bool = False


def _is_tracing_enabled() -> bool:
    """Check if tracing should be enabled.

    Tracing is only enabled when:
    1. OTEL_SDK_DISABLED is not set to "true"
    2. OTEL_EXPORTER_OTLP_ENDPOINT is explicitly set (not using localhost default)

    This prevents errors on Railway where no OTEL collector is running.
    """
    # Check explicit disable flag
    if os.getenv("OTEL_SDK_DISABLED", "").lower() == "true":
        return False

    # Only enable if endpoint is explicitly configured
    # (not localhost default which won't work on Railway)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if not endpoint:
        return False

    # localhost endpoints won't work on Railway
    if "localhost" in endpoint or "127.0.0.1" in endpoint:
        # Railway auto-sets these env vars - no manual config needed
        is_railway = bool(
            os.getenv("RAILWAY_SERVICE_NAME")
            or os.getenv("RAILWAY_ENVIRONMENT_NAME")
            or os.getenv("RAILWAY_PROJECT_NAME")
        )
        if is_railway:
            return False

    return True


def setup_tracing() -> None:
    """Setup OpenTelemetry tracing.

    Configures tracing with OTLP exporter to send traces to OTEL Collector.
    Instruments FastAPI, SQLAlchemy, and HTTPX automatically.

    Tracing is automatically disabled on Railway unless a remote OTEL
    collector endpoint is explicitly configured.
    """
    global _tracer_provider, _tracing_enabled

    if _tracer_provider is not None:
        logger.debug("tracing_already_setup")
        return

    # Check if tracing should be enabled
    if not _is_tracing_enabled():
        logger.info(
            "tracing_disabled",
            reason="OTEL_EXPORTER_OTLP_ENDPOINT not configured or localhost on Railway",
        )
        _tracing_enabled = False
        return

    settings = get_settings()

    # Get configuration from environment
    otel_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    service_name = os.getenv("OTEL_SERVICE_NAME", "polytrader")
    sampler = os.getenv("OTEL_TRACES_SAMPLER", "always_on")

    # Import exporter only when needed (avoids import errors if not installed)
    try:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    except ImportError:
        logger.warning("tracing_disabled", reason="opentelemetry-exporter-otlp not installed")
        _tracing_enabled = False
        return

    # Create resource
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": "0.1.0",
            "deployment.environment": settings.environment,
        }
    )

    # Create tracer provider
    _tracer_provider = TracerProvider(resource=resource)

    # Configure sampler
    if sampler == "always_on":
        from opentelemetry.sdk.trace.sampling import ALWAYS_ON

        _tracer_provider.sampler = ALWAYS_ON
    elif sampler == "traceidratio":
        from opentelemetry.sdk.trace.sampling import TraceIdRatioBased

        ratio = float(os.getenv("OTEL_TRACES_SAMPLER_ARG", "1.0"))
        _tracer_provider.sampler = TraceIdRatioBased(ratio)
    else:
        from opentelemetry.sdk.trace.sampling import ALWAYS_ON

        _tracer_provider.sampler = ALWAYS_ON

    # Create OTLP exporter
    otlp_exporter = OTLPSpanExporter(
        endpoint=otel_endpoint,
        insecure=True,  # For local development
    )

    # Add span processor
    span_processor = BatchSpanProcessor(otlp_exporter)
    _tracer_provider.add_span_processor(span_processor)

    # Set global tracer provider
    trace.set_tracer_provider(_tracer_provider)
    _tracing_enabled = True

    logger.info(
        "tracing_setup",
        endpoint=otel_endpoint,
        service_name=service_name,
        sampler=sampler,
    )


def get_tracer(name: str):
    """Get a tracer instance.
    
    Args:
        name: Tracer name (usually module name).
    
    Returns:
        Tracer instance.
    """
    return trace.get_tracer(name)


def instrument_fastapi(app) -> None:
    """Instrument FastAPI application with OpenTelemetry.
    
    Args:
        app: FastAPI application instance.
    """
    FastAPIInstrumentor.instrument_app(app)
    logger.debug("fastapi_instrumented")


def instrument_sqlalchemy() -> None:
    """Instrument SQLAlchemy with OpenTelemetry."""
    SQLAlchemyInstrumentor().instrument()
    logger.debug("sqlalchemy_instrumented")


def instrument_httpx() -> None:
    """Instrument HTTPX with OpenTelemetry."""
    HTTPXClientInstrumentor().instrument()
    logger.debug("httpx_instrumented")


# =============================================================================
# Trade Context Propagation
# =============================================================================
# Links trading operations: signal -> execution -> reconciliation
# Uses ContextVar for thread-safe context propagation

# Context variable for current trade context
_trade_context: ContextVar[Optional["TradeContext"]] = ContextVar("trade_context", default=None)


@dataclass
class TradeContext:
    """Context for tracking a trading operation through the system.

    Links signal generation → order execution → reconciliation.
    """

    # Unique identifier for this trade flow
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    # Market being traded
    market_id: Optional[str] = None

    # Signal that triggered this trade
    signal_id: Optional[str] = None
    strategy_name: Optional[str] = None

    # Order details (populated during execution)
    order_id: Optional[str] = None
    broker_order_id: Optional[str] = None

    # Timing
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    signal_generated_at: Optional[datetime] = None
    order_submitted_at: Optional[datetime] = None
    order_filled_at: Optional[datetime] = None

    # Additional metadata
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_log_context(self) -> dict[str, Any]:
        """Convert to dictionary for structured logging.

        Returns:
            Dictionary with trace context for logging.
        """
        return {
            "trade_trace_id": self.trace_id,
            "market_id": self.market_id,
            "signal_id": self.signal_id,
            "strategy_name": self.strategy_name,
            "order_id": self.order_id,
            "broker_order_id": self.broker_order_id,
        }

    def to_span_attributes(self) -> dict[str, str]:
        """Convert to OpenTelemetry span attributes.

        Returns:
            Dictionary of span attributes.
        """
        attrs = {
            "trade.trace_id": self.trace_id,
            "trade.started_at": self.started_at.isoformat(),
        }
        if self.market_id:
            attrs["trade.market_id"] = self.market_id
        if self.signal_id:
            attrs["trade.signal_id"] = self.signal_id
        if self.strategy_name:
            attrs["trade.strategy_name"] = self.strategy_name
        if self.order_id:
            attrs["trade.order_id"] = self.order_id
        if self.broker_order_id:
            attrs["trade.broker_order_id"] = self.broker_order_id
        return attrs


def create_trade_context(
    market_id: Optional[str] = None,
    signal_id: Optional[str] = None,
    strategy_name: Optional[str] = None,
    **metadata,
) -> TradeContext:
    """Create and set a new trade context.

    Args:
        market_id: Market being traded.
        signal_id: Signal that triggered this trade.
        strategy_name: Strategy that generated the signal.
        **metadata: Additional metadata.

    Returns:
        New TradeContext instance.
    """
    ctx = TradeContext(
        market_id=market_id,
        signal_id=signal_id,
        strategy_name=strategy_name,
        signal_generated_at=datetime.now(timezone.utc),
        metadata=metadata,
    )
    _trade_context.set(ctx)

    # Also set OpenTelemetry span attributes if tracing is enabled
    if _tracing_enabled:
        current_span = trace.get_current_span()
        if current_span and current_span.is_recording():
            for key, value in ctx.to_span_attributes().items():
                current_span.set_attribute(key, value)

    logger.debug("trade_context_created", **ctx.to_log_context())
    return ctx


def get_trade_context() -> Optional[TradeContext]:
    """Get the current trade context.

    Returns:
        Current TradeContext or None if not set.
    """
    return _trade_context.get()


def update_trade_context(
    order_id: Optional[str] = None,
    broker_order_id: Optional[str] = None,
    order_submitted_at: Optional[datetime] = None,
    order_filled_at: Optional[datetime] = None,
    **metadata,
) -> Optional[TradeContext]:
    """Update the current trade context with execution details.

    Args:
        order_id: Local order ID.
        broker_order_id: Broker-assigned order ID.
        order_submitted_at: When order was submitted.
        order_filled_at: When order was filled.
        **metadata: Additional metadata to merge.

    Returns:
        Updated TradeContext or None if no context exists.
    """
    ctx = _trade_context.get()
    if ctx is None:
        return None

    if order_id:
        ctx.order_id = order_id
    if broker_order_id:
        ctx.broker_order_id = broker_order_id
    if order_submitted_at:
        ctx.order_submitted_at = order_submitted_at
    if order_filled_at:
        ctx.order_filled_at = order_filled_at
    if metadata:
        ctx.metadata.update(metadata)

    # Update OpenTelemetry span attributes
    if _tracing_enabled:
        current_span = trace.get_current_span()
        if current_span and current_span.is_recording():
            for key, value in ctx.to_span_attributes().items():
                current_span.set_attribute(key, value)

    logger.debug("trade_context_updated", **ctx.to_log_context())
    return ctx


def clear_trade_context() -> None:
    """Clear the current trade context."""
    ctx = _trade_context.get()
    if ctx:
        logger.debug("trade_context_cleared", trade_trace_id=ctx.trace_id)
    _trade_context.set(None)


class trade_span:
    """Context manager for creating a traced trading operation.

    Example:
        with trade_span("signal_generation", market_id="abc") as ctx:
            # Generate signal
            ctx.signal_id = "sig_123"
            # ...
    """

    def __init__(
        self,
        operation_name: str,
        market_id: Optional[str] = None,
        signal_id: Optional[str] = None,
        strategy_name: Optional[str] = None,
        **metadata,
    ):
        """Initialize trade span.

        Args:
            operation_name: Name of the operation (e.g., "signal_generation").
            market_id: Market being traded.
            signal_id: Signal ID if known.
            strategy_name: Strategy name.
            **metadata: Additional metadata.
        """
        self.operation_name = operation_name
        self.market_id = market_id
        self.signal_id = signal_id
        self.strategy_name = strategy_name
        self.metadata = metadata
        self._context: Optional[TradeContext] = None
        self._otel_span = None
        self._token = None

    def __enter__(self) -> TradeContext:
        """Enter the trade span context."""
        # Check if there's an existing context (nested operation)
        existing = get_trade_context()
        if existing:
            # Use existing context but add operation metadata
            self._context = existing
            self._context.metadata[f"{self.operation_name}_started"] = datetime.now(
                timezone.utc
            ).isoformat()
        else:
            # Create new context
            self._context = create_trade_context(
                market_id=self.market_id,
                signal_id=self.signal_id,
                strategy_name=self.strategy_name,
                **self.metadata,
            )

        # Start OpenTelemetry span if enabled
        if _tracing_enabled:
            tracer = get_tracer("polytrader.trading")
            self._otel_span = tracer.start_span(self.operation_name)
            self._otel_span.__enter__()
            for key, value in self._context.to_span_attributes().items():
                self._otel_span.set_attribute(key, value)

        return self._context

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit the trade span context."""
        if self._context:
            self._context.metadata[f"{self.operation_name}_completed"] = datetime.now(
                timezone.utc
            ).isoformat()
            if exc_type:
                self._context.metadata[f"{self.operation_name}_error"] = str(exc_val)

        if self._otel_span:
            if exc_type:
                self._otel_span.set_attribute("error", True)
                self._otel_span.set_attribute("error.message", str(exc_val))
            self._otel_span.__exit__(exc_type, exc_val, exc_tb)

        return False  # Don't suppress exceptions
