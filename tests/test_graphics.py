"""Tests for graphics API and CRUD operations."""

import json
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud.users import create_user
from app.db.crud.graphics import create_graphic, get_graphic_by_id
from app.auth.local import hash_password
from app.graphics.models import GraphicCreate, Widget, WidgetConfig


# Sample SVG for testing
SAMPLE_SVG = """<svg width="800" height="600" xmlns="http://www.w3.org/2000/svg">
  <rect width="800" height="600" fill="#f0f0f0"/>
  <text x="400" y="300" text-anchor="middle">Dashboard</text>
</svg>"""

SAMPLE_WIDGETS = [
    {
        "id": "gauge-1",
        "type": "gauge",
        "x": 50,
        "y": 50,
        "width": 200,
        "height": 200,
        "config": {
            "point_id": "192.168.1.1:analogValue:1",
            "min": 0,
            "max": 100,
            "units": "°F",
            "thresholds": {"warn": 80, "critical": 95},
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
            password_hash=hash_password("pass"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        # Create graphic
        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="Test Dashboard",
            description="A test dashboard",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
        )
        await async_session.commit()

        assert graphic.id is not None
        assert graphic.name == "Test Dashboard"
        assert graphic.slug == "test-dashboard"
        assert graphic.is_published is False
        assert graphic.created_by == user.id

    @pytest.mark.asyncio
    async def test_get_graphic_by_id(self, async_session: AsyncSession):
        """Test retrieving a graphic by ID."""
        user = await create_user(
            async_session,
            username="user2",
            email="user2@example.com",
            display_name="User 2",
            password_hash=hash_password("pass"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="My Graphic",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
        )
        await async_session.commit()

        retrieved = await get_graphic_by_id(async_session, graphic.id)
        assert retrieved is not None
        assert retrieved.name == "My Graphic"

    @pytest.mark.asyncio
    async def test_slug_generation(self, async_session: AsyncSession):
        """Test that slugs are generated correctly."""
        user = await create_user(
            async_session,
            username="user3",
            email="user3@example.com",
            display_name="User 3",
            password_hash=hash_password("pass"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        # Create first graphic
        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic1 = await create_graphic(
            async_session,
            name="Test Graphic",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
        )
        await async_session.commit()

        assert graphic1.slug == "test-graphic"

        # Create second with same name - should deduplicate
        graphic2 = await create_graphic(
            async_session,
            name="Test Graphic",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
        )
        await async_session.commit()

        assert graphic2.slug.startswith("test-graphic-")


class TestGraphicsAPI:
    """Test graphics REST API endpoints."""

    @pytest.mark.asyncio
    async def test_create_graphic_endpoint(
        self, client: AsyncClient, authed_client: tuple[AsyncClient, object], async_session: AsyncSession
    ):
        """Test POST /api/graphics endpoint."""
        auth_client, user = authed_client

        payload = {
            "name": "API Test Graphic",
            "description": "Created via API",
            "svg_background": SAMPLE_SVG,
            "widgets": SAMPLE_WIDGETS,
        }

        response = await auth_client.post("/api/graphics", json=payload)
        assert response.status_code == 200, response.text

        data = response.json()
        assert data["name"] == "API Test Graphic"
        assert data["created_by"] == user.id
        assert data["is_published"] is False

    @pytest.mark.asyncio
    async def test_list_graphics_public(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test GET /api/graphics (public, published only)."""
        # Create user and graphic
        user = await create_user(
            async_session,
            username="user4",
            email="user4@example.com",
            display_name="User 4",
            password_hash=hash_password("pass"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="Published Graphic",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
            is_published=True,
        )
        await async_session.commit()

        # List graphics (public)
        response = await client.get("/api/graphics")
        assert response.status_code == 200

        data = response.json()
        assert len(data) >= 1
        # Should only see published graphics
        assert any(g["id"] == graphic.id for g in data)

    @pytest.mark.asyncio
    async def test_get_graphic_requires_published(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test that unpublished graphics return 403."""
        user = await create_user(
            async_session,
            username="user5",
            email="user5@example.com",
            display_name="User 5",
            password_hash=hash_password("pass"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="Unpublished",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
            is_published=False,
        )
        await async_session.commit()

        response = await client.get(f"/api/graphics/{graphic.id}")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_update_graphic_requires_owner(
        self, client: AsyncClient, authed_client: tuple[AsyncClient, object], async_session: AsyncSession
    ):
        """Test that only owner can update graphic."""
        auth_client, owner = authed_client

        other_user = await create_user(
            async_session,
            username="other",
            email="other@example.com",
            display_name="Other User",
            password_hash=hash_password("pass"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        # Create graphic as other user
        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="Other's Graphic",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=other_user.id,
        )
        await async_session.commit()

        # Try to update as different user
        payload = {"name": "Hacked Name"}
        response = await auth_client.put(f"/api/graphics/{graphic.id}", json=payload)
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_delete_graphic(
        self, client: AsyncClient, authed_client: tuple[AsyncClient, object], async_session: AsyncSession
    ):
        """Test deleting a graphic."""
        auth_client, user = authed_client

        # Create graphic
        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="To Delete",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
        )
        await async_session.commit()

        # Delete it
        response = await auth_client.delete(f"/api/graphics/{graphic.id}")
        assert response.status_code == 200

        # Verify it's gone
        deleted = await get_graphic_by_id(async_session, graphic.id)
        assert deleted is None

    @pytest.mark.asyncio
    async def test_duplicate_graphic(
        self, client: AsyncClient, authed_client: tuple[AsyncClient, object], async_session: AsyncSession
    ):
        """Test duplicating a graphic."""
        auth_client, user = authed_client

        # Create original
        widgets_json = json.dumps(SAMPLE_WIDGETS)
        original = await create_graphic(
            async_session,
            name="Original",
            description="Original description",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
        )
        await async_session.commit()

        # Duplicate
        response = await auth_client.post(f"/api/graphics/{original.id}/duplicate")
        assert response.status_code == 200

        data = response.json()
        assert "copy" in data["name"].lower()
        assert data["created_by"] == user.id

    @pytest.mark.asyncio
    async def test_toggle_publish(
        self, client: AsyncClient, authed_client: tuple[AsyncClient, object], async_session: AsyncSession
    ):
        """Test publishing/unpublishing a graphic."""
        auth_client, user = authed_client

        # Create graphic
        widgets_json = json.dumps(SAMPLE_WIDGETS)
        graphic = await create_graphic(
            async_session,
            name="To Publish",
            svg_background=SAMPLE_SVG,
            widgets=widgets_json,
            created_by=user.id,
            is_published=False,
        )
        await async_session.commit()

        # Publish
        response = await auth_client.post(f"/api/graphics/{graphic.id}/publish")
        assert response.status_code == 200

        data = response.json()
        assert data["is_published"] is True

        # Unpublish
        response = await auth_client.post(f"/api/graphics/{graphic.id}/publish")
        assert response.status_code == 200

        data = response.json()
        assert data["is_published"] is False


__all__ = [
    "TestGraphicsCRUD",
    "TestGraphicsAPI",
]
