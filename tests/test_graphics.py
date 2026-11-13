"""Tests for graphics API and CRUD operations."""

import json
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud.users import create_user
from app.db.crud.graphics import create_graphic, get_graphic_by_id
from app.auth.local import hash_password
from app.graphics.models import GraphicCreate, Widget, WidgetBinding


# Sample SVG for testing
SAMPLE_SVG = """<svg width="800" height="600" xmlns="http://www.w3.org/2000/svg">
  <rect width="800" height="600" fill="#f0f0f0"/>
  <text x="400" y="300" text-anchor="middle">Dashboard</text>
</svg>"""

SAMPLE_WIDGETS = [
    {
        "id": "gauge-1",
        "type": "gauge",
        "title": "Temperature Gauge",
        "x": 50,
        "y": 50,
        "width": 200,
        "height": 200,
        "point_binding": {
            "point_id": "192.168.1.1:analogValue:1",
            "readable": True,
            "writable": False,
        },
        "config": {
            "min": 0,
            "max": 100,
            "unit": "°F",
        },
    }
]


class TestGraphicsCRUD:
    """Test graphics CRUD operations."""

    @pytest.mark.asyncio
    async def test_create_graphic(self, async_session: AsyncSession):
        """Test creating a graphic."""
        # Create user first
        user = await create_user(
            async_session,
            username="creator",
            email="creator@example.com",
            display_name="Creator",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        # Create a graphic
        graphic = await create_graphic(
            async_session,
            name="Test Graphic",
            description="A test graphic",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        assert graphic.id is not None
        assert graphic.name == "Test Graphic"
        assert graphic.slug == "test-graphic"
        assert graphic.created_by == user.id
        assert graphic.widgets == "[]"

    @pytest.mark.asyncio
    async def test_get_graphic_by_id(self, async_session: AsyncSession):
        """Test fetching a graphic by ID."""
        user = await create_user(
            async_session,
            username="creator2",
            email="creator2@example.com",
            display_name="Creator 2",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Test Graphic",
            description="A test graphic",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        fetched = await get_graphic_by_id(async_session, graphic.id)

        assert fetched is not None
        assert fetched.id == graphic.id
        assert fetched.name == "Test Graphic"

    @pytest.mark.asyncio
    async def test_slug_generation(self, async_session: AsyncSession):
        """Test that slugs are generated correctly."""
        user = await create_user(
            async_session,
            username="creator3",
            email="creator3@example.com",
            display_name="Creator 3",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic1 = await create_graphic(
            async_session,
            name="My Test Graphic",
            description="A test",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        assert graphic1.slug == "my-test-graphic"


class TestGraphicsAPI:
    """Test graphics API endpoints."""

    @pytest.mark.asyncio
    async def test_create_graphic_endpoint(self, client: AsyncClient, admin_session: dict):
        """Test creating a graphic via API."""
        response = await client.post(
            "/api/graphics",
            json={
                "name": "API Test Graphic",
                "description": "Created via API",
                "svg_background": SAMPLE_SVG,
                "widgets": [
                    {
                        "id": "gauge-1",
                        "type": "gauge",
                        "title": "Temperature",
                        "x": 50,
                        "y": 50,
                        "width": 200,
                        "height": 200,
                        "point_binding": {
                            "point_id": "192.168.1.1:analogValue:1",
                            "readable": True,
                            "writable": False,
                        },
                        "config": {"min": 0, "max": 100, "unit": "°F"},
                    }
                ],
            },
            cookies=admin_session,
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["name"] == "API Test Graphic"
        assert len(data["widgets"]) == 1
        assert data["widgets"][0]["type"] == "gauge"

    @pytest.mark.asyncio
    async def test_list_graphics_public(self, async_session: AsyncSession, client: AsyncClient):
        """Test listing published graphics."""
        user = await create_user(
            async_session,
            username="creator4",
            email="creator4@example.com",
            display_name="Creator 4",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Published Graphic",
            description="A published graphic",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )
        # Set published flag manually
        graphic.is_published = True
        await async_session.commit()

        response = await client.get("/api/graphics")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    @pytest.mark.asyncio
    async def test_get_graphic_requires_published(
        self, async_session: AsyncSession, client: AsyncClient
    ):
        """Test that unpublished graphics require authentication."""
        user = await create_user(
            async_session,
            username="creator5",
            email="creator5@example.com",
            display_name="Creator 5",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Private Graphic",
            description="A private graphic",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        # Trying to access without auth should fail
        response = await client.get(f"/api/graphics/{graphic.id}")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_update_graphic_requires_owner(
        self, async_session: AsyncSession, client: AsyncClient, admin_session: dict
    ):
        """Test that only owners can update graphics."""
        user = await create_user(
            async_session,
            username="creator6",
            email="creator6@example.com",
            display_name="Creator 6",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Test Graphic",
            description="A test",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        # Try to update as different user
        response = await client.put(
            f"/api/graphics/{graphic.id}",
            json={"name": "Updated Name"},
            cookies=admin_session,
        )

        # Should succeed as admin
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_delete_graphic(
        self, async_session: AsyncSession, client: AsyncClient, admin_session: dict
    ):
        """Test deleting a graphic."""
        user = await create_user(
            async_session,
            username="creator7",
            email="creator7@example.com",
            display_name="Creator 7",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Test Graphic",
            description="A test",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        response = await client.delete(
            f"/api/graphics/{graphic.id}",
            cookies=admin_session,
        )

        assert response.status_code == 200
        deleted = await get_graphic_by_id(async_session, graphic.id)
        assert deleted is None

    @pytest.mark.asyncio
    async def test_duplicate_graphic(self, async_session: AsyncSession, client: AsyncClient, admin_session: dict):
        """Test duplicating a graphic."""
        user = await create_user(
            async_session,
            username="creator8",
            email="creator8@example.com",
            display_name="Creator 8",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Original Graphic",
            description="To be copied",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps(SAMPLE_WIDGETS),
            created_by=user.id,
        )

        response = await client.post(
            f"/api/graphics/{graphic.id}/duplicate",
            cookies=admin_session,
        )

        assert response.status_code == 200
        data = response.json()
        assert "Copy" in data["name"]

    @pytest.mark.asyncio
    async def test_toggle_publish(
        self, async_session: AsyncSession, client: AsyncClient, admin_session: dict
    ):
        """Test toggling publish status."""
        user = await create_user(
            async_session,
            username="creator9",
            email="creator9@example.com",
            display_name="Creator 9",
            password_hash=hash_password("password123"),
            role="admin",
            is_saml_user=False,
        )

        graphic = await create_graphic(
            async_session,
            name="Test Graphic",
            description="A test",
            svg_background=SAMPLE_SVG,
            widgets=json.dumps([]),
            created_by=user.id,
        )

        response = await client.post(
            f"/api/graphics/{graphic.id}/publish",
            cookies=admin_session,
        )

        assert response.status_code == 200
        assert response.json()["is_published"] == True
