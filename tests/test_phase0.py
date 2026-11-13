"""
Phase 0 foundation tests - verify basic app structure.
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.settings import get_settings
from app.bacnet import BACnetManager, COVManager


def test_app_created():
    """Verify FastAPI app is created."""
    assert app is not None
    assert app.title == "dart-bms"


def test_health_endpoint():
    """Test /health endpoint."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "bacnet" in data
    assert "db" in data


def test_settings_loaded():
    """Verify settings can be loaded."""
    settings = get_settings()
    assert settings is not None
    # In dev mode, BACNET_MOCK should be true
    assert settings.bacnet_mock == True


def test_static_files():
    """Verify static files are mounted."""
    client = TestClient(app)
    # Just verify the mount doesn't crash - files may not exist yet
    response = client.get("/static/css/app.css")
    # Will be 404 but shouldn't raise


def test_home_page():
    """Verify home page loads."""
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200
    assert "dart-bms" in response.text


def test_login_page():
    """Verify login page loads."""
    client = TestClient(app)
    response = client.get("/login")
    assert response.status_code == 200
    assert "Sign in" in response.text
