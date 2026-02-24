"""
Shared fixtures for performance tests.

Performance tests may need integration fixtures (test_database)
so we import them from the integration conftest.
"""

import pytest

# Import integration fixtures for performance tests that need database
pytest_plugins = ["tests.integration.conftest"]
