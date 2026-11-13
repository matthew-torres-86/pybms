"""Test configuration and fixtures."""

import pytest


@pytest.fixture
async def db():
    """In-memory test database. To be implemented in Phase 1."""
    yield None
