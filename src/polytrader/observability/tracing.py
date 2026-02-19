"""
OpenTelemetry distributed tracing setup.
"""

import os
from typing import Optional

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
