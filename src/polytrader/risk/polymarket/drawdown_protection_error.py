"""
Drawdown Protection Exceptions.

Custom exceptions for drawdown protection failures.
"""

from __future__ import annotations


class DrawdownProtectionError(Exception):
    """Critical failure in drawdown protection system.

    Raised when drawdown protection cannot function correctly,
    such as missing execution service or failure to close positions
    during a drawdown breach.

    This exception indicates a CRITICAL issue that requires immediate attention.
    """

    pass


class PositionClosureError(DrawdownProtectionError):
    """Failed to close positions during drawdown breach.

    Raised when positions cannot be closed despite drawdown threshold
    being breached. This is a critical failure that requires manual intervention.
    """

    def __init__(
        self,
        message: str,
        total_positions: int = 0,
        closed_successfully: int = 0,
        failed_positions: list[tuple[int, str]] | None = None,
    ):
        """Initialize position closure error.

        Args:
            message: Error message
            total_positions: Total number of positions that needed to be closed
            closed_successfully: Number of positions closed successfully
            failed_positions: List of (position_id, error_message) tuples for failed closures
        """
        super().__init__(message)
        self.total_positions = total_positions
        self.closed_successfully = closed_successfully
        self.failed_positions = failed_positions or []
        self.failed_count = len(self.failed_positions)

    def __str__(self) -> str:
        """Return detailed error message."""
        base_msg = super().__str__()
        if self.total_positions > 0:
            return (
                f"{base_msg}\n"
                f"Total positions: {self.total_positions}, "
                f"Closed successfully: {self.closed_successfully}, "
                f"Failed: {self.failed_count}"
            )
        return base_msg
