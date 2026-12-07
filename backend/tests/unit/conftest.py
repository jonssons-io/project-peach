"""Unit-test fixtures: the app with its repositories replaced by mocks."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repositories.deps import get_status_repository


@pytest.fixture
def mock_status_repository() -> MagicMock:
    """A mock that implements StatusRepositoryProtocol."""
    repo = MagicMock()
    repo.get_value = AsyncMock(return_value="Hello from Peach")
    return repo


@pytest.fixture
def client(mock_status_repository: MagicMock) -> Iterator[TestClient]:
    """TestClient with real auth and mocked repositories. Unhandled errors become responses, as in production."""
    app.dependency_overrides[get_status_repository] = lambda: mock_status_repository
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_status_repository, None)
