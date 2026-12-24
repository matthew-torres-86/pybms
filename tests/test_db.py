"""
Database layer tests.
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.crud import (
    create_graphic,
    create_user,
    deactivate_user,
    duplicate_graphic,
    get_graphic_by_slug,
    get_user_by_email,
    get_user_by_id,
    toggle_published,
    update_user_role,
    update_user_settings,
)
from app.db.models.user import Base


@pytest.fixture
async def test_db():
    """Create in-memory test database."""
    # Use in-memory SQLite
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )

    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Create session factory
    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with AsyncSessionLocal() as session:
        yield session
        await session.close()

    await engine.dispose()


class TestUserCRUD:
    """User CRUD operation tests."""

    @pytest.mark.asyncio
    async def test_create_user(self, test_db):
        """Test creating a user."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test User",
            role="viewer",
            is_saml_user=True,
        )

        assert user.id is not None
        assert user.email == "test@example.com"
        assert user.role == "viewer"
        assert user.is_saml_user == True

    @pytest.mark.asyncio
    async def test_get_user_by_id(self, test_db):
        """Test getting user by ID."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test User",
        )

        fetched = await get_user_by_id(test_db, user.id)
        assert fetched is not None
        assert fetched.id == user.id
        assert fetched.email == "test@example.com"

    @pytest.mark.asyncio
    async def test_get_user_by_email(self, test_db):
        """Test getting user by email."""
        user = await create_user(
            test_db,
            email="unique@example.com",
            display_name="Test User",
        )

        fetched = await get_user_by_email(test_db, "unique@example.com")
        assert fetched is not None
        assert fetched.id == user.id

    @pytest.mark.asyncio
    async def test_create_local_user(self, test_db):
        """Test creating a local user with username/password."""
        user = await create_user(
            test_db,
            username="localuser",
            display_name="Local User",
            password_hash="hashed_password_here",
            is_saml_user=False,
        )

        assert user.username == "localuser"
        assert user.password_hash == "hashed_password_here"
        assert user.is_saml_user == False

    @pytest.mark.asyncio
    async def test_update_user_role(self, test_db):
        """Test updating user role."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test User",
            role="viewer",
        )

        updated = await update_user_role(test_db, user.id, "operator")
        assert updated and updated.role == "operator"

    @pytest.mark.asyncio
    async def test_update_user_settings(self, test_db):
        """Test updating user settings."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test User",
        )

        updated = await update_user_settings(
            test_db,
            user.id,
            theme="dark",
            timezone="UTC",
        )
        assert updated
        assert updated.theme == "dark"
        assert updated.timezone == "UTC"

    @pytest.mark.asyncio
    async def test_deactivate_user(self, test_db):
        """Test deactivating a user."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test User",
        )

        deactivated = await deactivate_user(test_db, user.id)
        assert deactivated
        assert deactivated.is_active == False


class TestGraphicCRUD:
    """Graphics CRUD operation tests."""

    @pytest.mark.asyncio
    async def test_create_graphic(self, test_db):
        """Test creating a graphic."""
        user = await create_user(
            test_db,
            email="creator@example.com",
            display_name="Creator",
        )

        graphic = await create_graphic(
            test_db,
            name="Main Floor",
            created_by=user.id,
            description="Main floor HVAC status",
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
        )

        assert graphic.id is not None
        assert graphic.name == "Main Floor"
        assert graphic.slug == "main-floor"
        assert graphic.created_by == user.id
        assert graphic.is_published == False

    @pytest.mark.asyncio
    async def test_graphic_slug_generation(self, test_db):
        """Test slug generation with spaces and special chars."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test",
        )

        graphic = await create_graphic(
            test_db,
            name="Second Floor - HVAC Status!",
            created_by=user.id,
            description="Second floor HVAC status",
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
        )

        assert graphic.slug == "second-floor-hvac-status"

    @pytest.mark.asyncio
    async def test_graphic_slug_deduplication(self, test_db):
        """Test slug deduplication on conflicts."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test",
        )

        g1 = await create_graphic(
            test_db,
            name="Dashboard",
            description="Dashboard graphic",
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
            created_by=user.id,
        )

        g2 = await create_graphic(
            test_db,
            name="Dashboard",
            description="Dashboard graphic",
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
            created_by=user.id,
        )

        assert g1.slug == "dashboard"
        assert g2.slug == "dashboard-2"

    @pytest.mark.asyncio
    async def test_get_graphic_by_slug(self, test_db):
        """Test getting graphic by slug."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test",
        )

        graphic = await create_graphic(
            test_db,
            name="HVAC Status",
            description="HVAC status graphic",
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
            created_by=user.id,
        )

        fetched = await get_graphic_by_slug(test_db, "hvac-status")
        assert fetched is not None
        assert fetched.id == graphic.id

    @pytest.mark.asyncio
    async def test_duplicate_graphic(self, test_db):
        """Test duplicating a graphic."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test",
        )

        original = await create_graphic(
            test_db,
            name="Dashboard",
            description="Dashboard graphic",
            created_by=user.id,
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
        )

        copy = await duplicate_graphic(test_db, original.id, user.id)
        assert copy
        assert copy.name == "Dashboard (copy)"
        assert copy.svg_background == original.svg_background
        assert copy.widgets == original.widgets
        assert copy.is_published == False

    @pytest.mark.asyncio
    async def test_toggle_published(self, test_db):
        """Test toggling published state."""
        user = await create_user(
            test_db,
            email="test@example.com",
            display_name="Test",
        )

        graphic = await create_graphic(
            test_db,
            name="Dashboard",
            description="Dashboard graphic",
            svg_background="<svg></svg>",
            widgets='[{"type":"value"}]',
            created_by=user.id,
        )

        toggled = await toggle_published(test_db, graphic.id)
        assert toggled
        assert toggled.is_published == True
