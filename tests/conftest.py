"""Shared pytest fixtures for API tests.

FastAPI's TestClient is httpx-based under the hood, so this satisfies the
"use pytest and httpx" requirement without needing an extra async test
setup. Each test gets a fresh client, and because the lifespan handler
creates a brand-new MiniCache on every startup, each test also gets a
fresh, empty cache -- tests don't leak state into each other.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
