"""
FastAPI middleware for observability.
"""

import time
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from opentelemetry import trace

from polytrader.observability.tracing import get_tracer
from polytrader.core.logging import get_logger

logger = get_logger(__name__)
tracer = get_tracer(__name__)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """Middleware for adding observability to FastAPI requests."""

    async def dispatch(
        self, request: Request, call_next: Callable
    ) -> Response:
        """Process request with observability."""
        start_time = time.time()

        # Create span for request
        with tracer.start_as_current_span(
            f"{request.method} {request.url.path}"
        ) as span:
            span.set_attribute("http.method", request.method)
            span.set_attribute("http.url", str(request.url))
            span.set_attribute("http.route", request.url.path)

            try:
                response = await call_next(request)
                duration = time.time() - start_time

                span.set_attribute("http.status_code", response.status_code)
                span.set_attribute("http.duration", duration)

                # Add custom headers
                response.headers["X-Response-Time"] = f"{duration:.3f}"

                return response
            except Exception as e:
                duration = time.time() - start_time
                span.record_exception(e)
                from opentelemetry.trace import Status, StatusCode
                span.set_status(Status(StatusCode.ERROR, str(e)))
                raise
