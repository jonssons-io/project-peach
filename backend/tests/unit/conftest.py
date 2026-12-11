"""Unit-test fixtures: the app with its repositories replaced by mocks."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repositories.deps import get_household_repository, get_status_repository


@pytest.fixture
def mock_status_repository() -> MagicMock:
    """A mock that implements StatusRepositoryProtocol."""
    repo = MagicMock()
    repo.get_value = AsyncMock(return_value="Hello from Peach")
    return repo


@pytest.fixture
def mock_household_repository() -> MagicMock:
    """A mock that implements HouseholdRepositoryProtocol."""
    repo = MagicMock()
    repo.ensure = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def client(mock_status_repository: MagicMock, mock_household_repository: MagicMock) -> Iterator[TestClient]:
    """TestClient with real auth and mocked repositories. Unhandled errors become responses, as in production."""
    overrides = {
        get_status_repository: lambda: mock_status_repository,
        get_household_repository: lambda: mock_household_repository,
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)
