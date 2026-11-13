"""Test configuration and shared fixtures."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.db.crud.users import create_user
from app.auth.local import hash_password
from app.bacnet import BACnetManager, COVManager


@pytest.fixture
async def async_session():
    """In-memory SQLite test database session."""
    from app.db.models import Base
    
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    
    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    
    async with AsyncSessionLocal() as session:
        yield session
        await session.close()
    
    await engine.dispose()


@pytest.fixture
async def client(async_session: AsyncSession):
    """FastAPI async test client with mocked database and BACnet."""
    from app.main import app
    from app.db.engine import get_db
    
    # Override the get_db dependency to use the test session
    async def override_get_db():
        yield async_session
    
    app.dependency_overrides[get_db] = override_get_db
    
    # Initialize BACnet managers (mock mode)
    bacnet = BACnetManager(use_mock=True)
    cov = COVManager()
    app.state.bacnet = bacnet
    app.state.cov = cov
    
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client
    
    # Clean up
    app.dependency_overrides.clear()


@pytest.fixture
async def authed_client(async_session: AsyncSession, client: AsyncClient):
    """Authenticated test client with a logged-in local user."""
    from app.db.models import User
    
    # Create a test user
    user = await create_user(
        async_session,
        username="test_user",
        email="test@example.com",
        display_name="Test User",
        password_hash=hash_password("test_password"),
        role="viewer",
        is_saml_user=False,
    )
    await async_session.commit()
    
    # Login
    response = await client.post(
        "/api/auth/login",
        json={"username": "test_user", "password": "test_password"},
    )
    assert response.status_code == 200, f"Login failed: {response.json()}"
    
    return client, user


@pytest.fixture
async def admin_session(async_session: AsyncSession, client: AsyncClient):
    """Create an admin user and return session cookies."""
    # Create an admin user
    admin = await create_user(
        async_session,
        username="admin_user",
        email="admin@example.com",
        display_name="Admin User",
        password_hash=hash_password("admin_password"),
        role="admin",
        is_saml_user=False,
    )
    await async_session.commit()
    
    # Login to get session
    response = await client.post(
        "/api/auth/login",
        json={"username": "admin_user", "password": "admin_password"},
    )
    assert response.status_code == 200, f"Admin login failed: {response.json()}"
    
    return response.cookies
