"""
Data validation utilities for production hardening.

Provides comprehensive validation for all external data to prevent
bad data from entering the system.
"""

from datetime import datetime, timezone
from typing import Any, Optional

from polytrader.core.exceptions import (
    DataValidationError,
    MissingDataError,
    StaleDataError,
)


# ============================================================================
# Price Validation
# ============================================================================


def validate_price(
    price: float,
    field_name: str = "price",
    min_price: float = 0.0,
    max_price: float = 1.0,
) -> None:
    """Validate price is in valid range.

    Args:
        price: Price value to validate.
        field_name: Name of field for error messages.
        min_price: Minimum valid price.
        max_price: Maximum valid price.

    Raises:
        DataValidationError: If price is invalid.
    """
    if not isinstance(price, (int, float)):
        raise DataValidationError(
            f"{field_name} must be numeric, got {type(price).__name__}",
            context={"field": field_name, "value": str(price)},
        )

    if not min_price <= price <= max_price:
        raise DataValidationError(
            f"{field_name} must be between {min_price} and {max_price}, got {price}",
            context={"field": field_name, "value": price, "min": min_price, "max": max_price},
        )


def validate_probability(prob: float, field_name: str = "probability") -> None:
    """Validate probability is in [0, 1].

    Args:
        prob: Probability value.
        field_name: Name of field for error messages.

    Raises:
        DataValidationError: If probability is invalid.
    """
    validate_price(prob, field_name=field_name, min_price=0.0, max_price=1.0)


# ============================================================================
# Signal Validation
# ============================================================================


def validate_signal_strength(strength: float) -> None:
    """Validate signal strength is in [0, 1].

    Args:
        strength: Signal strength value.

    Raises:
        DataValidationError: If strength is invalid.
    """
    if not isinstance(strength, (int, float)):
        raise DataValidationError(
            f"Signal strength must be numeric, got {type(strength).__name__}",
            context={"value": str(strength)},
        )

    if not 0 <= strength <= 1:
        raise DataValidationError(
            f"Signal strength must be in [0, 1], got {strength}",
            context={"value": strength},
        )


def validate_confidence(confidence: float) -> None:
    """Validate confidence is in [0, 1].

    Args:
        confidence: Confidence value.

    Raises:
        DataValidationError: If confidence is invalid.
    """
    if not isinstance(confidence, (int, float)):
        raise DataValidationError(
            f"Confidence must be numeric, got {type(confidence).__name__}",
            context={"value": str(confidence)},
        )

    if not 0 <= confidence <= 1:
        raise DataValidationError(
            f"Confidence must be in [0, 1], got {confidence}",
            context={"value": confidence},
        )


def validate_direction(direction: str) -> None:
    """Validate signal direction is valid.

    Args:
        direction: Signal direction.

    Raises:
        DataValidationError: If direction is invalid.
    """
    valid_directions = {"BUY", "SELL", "NEUTRAL", "SKIP"}
    if direction not in valid_directions:
        raise DataValidationError(
            f"Direction must be one of {valid_directions}, got '{direction}'",
            context={"value": direction, "valid": valid_directions},
        )


# ============================================================================
# Market Data Validation
# ============================================================================


def validate_market_data(market_data: dict[str, Any]) -> None:
    """Validate market data structure and values.

    Args:
        market_data: Market data dictionary.

    Raises:
        DataValidationError: If market data is invalid.
        MissingDataError: If required fields are missing.
    """
    # Check required fields
    required_fields = ["id", "question", "status"]
    for field in required_fields:
        if field not in market_data:
            raise MissingDataError(
                f"Missing required field: {field}",
                context={"field": field, "available_fields": list(market_data.keys())},
            )

    # Validate ID is not empty
    if not market_data["id"]:
        raise DataValidationError(
            "Market ID cannot be empty",
            context={"market_data": str(market_data)[:200]},
        )

    # Validate status is valid
    valid_statuses = {"open", "active", "closed", "resolved", "pending"}
    if market_data["status"] not in valid_statuses:
        raise DataValidationError(
            f"Invalid market status: {market_data['status']}",
            context={"status": market_data["status"], "valid_statuses": valid_statuses},
        )

    # Validate volume/liquidity if present
    if "volume" in market_data and market_data["volume"] is not None:
        if market_data["volume"] < 0:
            raise DataValidationError(
                "Market volume cannot be negative",
                context={"volume": market_data["volume"]},
            )

    if "liquidity" in market_data and market_data["liquidity"] is not None:
        if market_data["liquidity"] < 0:
            raise DataValidationError(
                "Market liquidity cannot be negative",
                context={"liquidity": market_data["liquidity"]},
            )


def validate_outcome_data(outcome_data: dict[str, Any]) -> None:
    """Validate outcome data structure and values.

    Args:
        outcome_data: Outcome data dictionary.

    Raises:
        DataValidationError: If outcome data is invalid.
        MissingDataError: If required fields are missing.
    """
    # Check required fields
    required_fields = ["id", "market_id", "name"]
    for field in required_fields:
        if field not in outcome_data:
            raise MissingDataError(
                f"Missing required field: {field}",
                context={"field": field},
            )

    # Validate price if present
    if "price" in outcome_data and outcome_data["price"] is not None:
        validate_price(outcome_data["price"], field_name="outcome price")


# ============================================================================
# Position Validation
# ============================================================================


def validate_position_size(size: float, max_size: Optional[float] = None) -> None:
    """Validate position size is positive and within limits.

    Args:
        size: Position size.
        max_size: Optional maximum position size.

    Raises:
        DataValidationError: If position size is invalid.
    """
    if not isinstance(size, (int, float)):
        raise DataValidationError(
            f"Position size must be numeric, got {type(size).__name__}",
            context={"value": str(size)},
        )

    if size < 0:
        raise DataValidationError(
            "Position size cannot be negative",
            context={"size": size},
        )

    if max_size is not None and size > max_size:
        raise DataValidationError(
            f"Position size {size} exceeds maximum {max_size}",
            context={"size": size, "max_size": max_size},
        )


def validate_quantity(quantity: float) -> None:
    """Validate quantity is positive.

    Args:
        quantity: Quantity value.

    Raises:
        DataValidationError: If quantity is invalid.
    """
    if not isinstance(quantity, (int, float)):
        raise DataValidationError(
            f"Quantity must be numeric, got {type(quantity).__name__}",
            context={"value": str(quantity)},
        )

    if quantity < 0:
        raise DataValidationError(
            "Quantity cannot be negative",
            context={"quantity": quantity},
        )


# ============================================================================
# Timestamp Validation
# ============================================================================


def validate_timestamp(
    timestamp: datetime,
    allow_future: bool = False,
    max_age_seconds: Optional[int] = None,
    field_name: str = "timestamp",
) -> None:
    """Validate timestamp is reasonable.

    Args:
        timestamp: Timestamp to validate.
        allow_future: Whether to allow future timestamps.
        max_age_seconds: Maximum age in seconds (for staleness check).
        field_name: Name of field for error messages.

    Raises:
        DataValidationError: If timestamp is invalid.
        StaleDataError: If timestamp is too old.
    """
    if not isinstance(timestamp, datetime):
        raise DataValidationError(
            f"{field_name} must be datetime, got {type(timestamp).__name__}",
            context={"field": field_name, "value": str(timestamp)},
        )

    now = datetime.now(timezone.utc)

    # Make timestamp timezone-aware if it isn't
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    # Check for future timestamps
    if not allow_future and timestamp > now:
        raise DataValidationError(
            f"{field_name} cannot be in the future",
            context={
                "field": field_name,
                "timestamp": timestamp.isoformat(),
                "now": now.isoformat(),
            },
        )

    # Check for stale data
    if max_age_seconds is not None:
        age_seconds = (now - timestamp).total_seconds()
        if age_seconds > max_age_seconds:
            raise StaleDataError(
                f"{field_name} is too old ({age_seconds:.0f}s)",
                context={
                    "field": field_name,
                    "timestamp": timestamp.isoformat(),
                    "age_seconds": age_seconds,
                    "max_age_seconds": max_age_seconds,
                },
            )


# ============================================================================
# Range Validation
# ============================================================================


def validate_range(
    value: float,
    min_value: Optional[float] = None,
    max_value: Optional[float] = None,
    field_name: str = "value",
) -> None:
    """Validate value is within range.

    Args:
        value: Value to validate.
        min_value: Minimum valid value.
        max_value: Maximum valid value.
        field_name: Name of field for error messages.

    Raises:
        DataValidationError: If value is out of range.
    """
    if not isinstance(value, (int, float)):
        raise DataValidationError(
            f"{field_name} must be numeric, got {type(value).__name__}",
            context={"field": field_name, "value": str(value)},
        )

    if min_value is not None and value < min_value:
        raise DataValidationError(
            f"{field_name} must be >= {min_value}, got {value}",
            context={"field": field_name, "value": value, "min": min_value},
        )

    if max_value is not None and value > max_value:
        raise DataValidationError(
            f"{field_name} must be <= {max_value}, got {value}",
            context={"field": field_name, "value": value, "max": max_value},
        )


# ============================================================================
# Required Field Validation
# ============================================================================


def validate_required_fields(
    data: dict[str, Any],
    required_fields: list[str],
    context_name: str = "data",
) -> None:
    """Validate all required fields are present.

    Args:
        data: Data dictionary to validate.
        required_fields: List of required field names.
        context_name: Name of data structure for error messages.

    Raises:
        MissingDataError: If any required fields are missing.
    """
    missing_fields = []
    for field in required_fields:
        if field not in data or data[field] is None:
            missing_fields.append(field)

    if missing_fields:
        raise MissingDataError(
            f"{context_name} is missing required fields: {missing_fields}",
            context={
                "context": context_name,
                "missing_fields": missing_fields,
                "available_fields": list(data.keys()),
            },
        )


# ============================================================================
# Enum Validation
# ============================================================================


def validate_enum(
    value: str,
    valid_values: set[str],
    field_name: str = "value",
) -> None:
    """Validate value is in allowed set.

    Args:
        value: Value to validate.
        valid_values: Set of valid values.
        field_name: Name of field for error messages.

    Raises:
        DataValidationError: If value is not in valid set.
    """
    if value not in valid_values:
        raise DataValidationError(
            f"{field_name} must be one of {valid_values}, got '{value}'",
            context={"field": field_name, "value": value, "valid_values": valid_values},
        )
