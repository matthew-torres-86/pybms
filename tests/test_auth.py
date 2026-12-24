"""
Tests for authentication and authorization.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.local import authenticate_local_user, hash_password, verify_password
from app.db.crud.users import create_user, get_user_by_username
from app.db.models.user import User


class TestPasswordHashing:
    """Test bcrypt password hashing."""

    def test_hash_password(self):
        """Test password hashing."""
        password = "my_secure_password_123"
        hashed = hash_password(password)
        assert hashed != password
        assert len(hashed) > 20  # bcrypt hashes are long

    def test_verify_password_correct(self):
        """Test password verification with correct password."""
        password = "correct_password"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True

    def test_verify_password_incorrect(self):
        """Test password verification with incorrect password."""
        password = "correct_password"
        hashed = hash_password(password)
        assert verify_password("wrong_password", hashed) is False

    def test_verify_password_empty(self):
        """Test password verification with empty password."""
        password = ""
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True
        assert verify_password("x", hashed) is False


class TestLocalAuth:
    """Test local username/password authentication."""

    @pytest.mark.asyncio
    async def test_authenticate_local_user_success(self, async_session: AsyncSession):
        """Test successful local user authentication."""
        # Create user with password
        password = "test_password_123"
        user = await create_user(
            async_session,
            username="test_user",
            email="test@example.com",
            display_name="Test User",
            password_hash=hash_password(password),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Authenticate
        authenticated = await authenticate_local_user(
            async_session, "test_user", password
        )
        assert authenticated is not None
        assert authenticated.id == user.id
        assert authenticated.username == "test_user"

    @pytest.mark.asyncio
    async def test_authenticate_local_user_wrong_password(
        self, async_session: AsyncSession
    ):
        """Test authentication fails with wrong password."""
        # Create user with password
        user = await create_user(
            async_session,
            username="test_user",
            email="test@example.com",
            display_name="Test User",
            password_hash=hash_password("correct_password"),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Try with wrong password
        authenticated = await authenticate_local_user(
            async_session, "test_user", "wrong_password"
        )
        assert authenticated is None

    @pytest.mark.asyncio
    async def test_authenticate_local_user_not_found(self, async_session: AsyncSession):
        """Test authentication fails for nonexistent user."""
        authenticated = await authenticate_local_user(
            async_session, "nonexistent_user", "password"
        )
        assert authenticated is None

    @pytest.mark.asyncio
    async def test_authenticate_saml_user_no_password(
        self, async_session: AsyncSession
    ):
        """Test SAML users cannot authenticate with password."""
        # Create SAML user (no password hash)
        user = await create_user(
            async_session,
            email="saml_user@example.com",
            display_name="SAML User",
            role="viewer",
            is_saml_user=True,
            password_hash=None,
        )
        await async_session.commit()

        # Try to authenticate (should fail because no password hash)
        authenticated = await authenticate_local_user(
            async_session, user.email, "any_password"
        )
        assert authenticated is None


class TestAuthEndpoints:
    """Test authentication endpoints."""

    @pytest.mark.asyncio
    async def test_local_login_success(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test successful local login."""
        # Create user
        password = "test_password_123"
        user = await create_user(
            async_session,
            username="test_user",
            email="test@example.com",
            display_name="Test User",
            password_hash=hash_password(password),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Login
        response = await client.post(
            "/api/auth/login",
            json={"username": "test_user", "password": password},
        )
        assert response.status_code == 200
        assert response.json()["success"] is True
        assert response.json()["user_id"] == user.id

    @pytest.mark.asyncio
    async def test_local_login_wrong_password(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test login fails with wrong password."""
        # Create user
        user = await create_user(
            async_session,
            username="test_user",
            email="test@example.com",
            display_name="Test User",
            password_hash=hash_password("correct_password"),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Try with wrong password
        response = await client.post(
            "/api/auth/login",
            json={"username": "test_user", "password": "wrong_password"},
        )
        assert response.status_code == 401
        assert "Invalid username or password" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_local_login_inactive_user(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test login fails for inactive users."""
        # Create inactive user
        user = await create_user(
            async_session,
            username="test_user",
            email="test@example.com",
            display_name="Test User",
            password_hash=hash_password("password"),
            role="viewer",
            is_saml_user=False,
        )
        user.is_active = False
        await async_session.commit()

        # Try to login
        response = await client.post(
            "/api/auth/login",
            json={"username": "test_user", "password": "password"},
        )
        assert response.status_code == 401
        assert "inactive" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_logout(self, authed_client: tuple[AsyncClient, User]):
        """Test logout clears session."""
        client, user = authed_client

        # Verify authenticated (can access protected endpoint)
        response = await client.get("/api/bacnet/status")
        assert response.status_code == 200

        # Logout
        response = await client.post("/api/auth/logout")
        assert response.status_code == 200
        assert response.json()["success"] is True

        # Verify not authenticated
        response = await client.get("/api/bacnet/status")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_change_password_success(
        self, authed_client: tuple[AsyncClient, User], async_session: AsyncSession
    ):
        """Test password change."""
        client, user = authed_client
        old_password = "test_password_123"
        new_password = "new_password_456"

        # Set initial password
        user = await get_user_by_username(async_session, user.username)
        from app.auth.local import hash_password

        assert user is not None
        user.password_hash = hash_password(old_password)
        await async_session.commit()

        # Change password
        response = await client.post(
            "/api/auth/password",
            json={"old_password": old_password, "new_password": new_password},
        )
        assert response.status_code == 200
        assert response.json()["success"] is True

        # Verify old password no longer works
        response = await client.post(
            "/api/auth/login",
            json={"username": user.username, "password": old_password},
        )
        assert response.status_code == 401

        # Verify new password works
        response = await client.post(
            "/api/auth/login",
            json={"username": user.username, "password": new_password},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_change_password_wrong_old(
        self, authed_client: tuple[AsyncClient, User]
    ):
        """Test password change fails with wrong old password."""
        client, user = authed_client

        response = await client.post(
            "/api/auth/password",
            json={"old_password": "wrong_old", "new_password": "new_password"},
        )
        assert response.status_code == 401
        assert "Incorrect password" in response.json()["detail"]


class TestAuthorizationRBAC:
    """Test role-based authorization."""

    @pytest.mark.asyncio
    async def test_viewer_can_read_points(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test viewer can read BACnet points."""
        # Create viewer user and login
        user = await create_user(
            async_session,
            username="viewer_user",
            email="viewer@example.com",
            display_name="Viewer",
            password_hash=hash_password("password"),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Login
        response = await client.post(
            "/api/auth/login",
            json={"username": "viewer_user", "password": "password"},
        )
        assert response.status_code == 200

        # Can read
        response = await client.get("/api/bacnet/status")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_viewer_cannot_write_points(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test viewer cannot write BACnet points."""
        # Create viewer user and login
        user = await create_user(
            async_session,
            username="viewer_user",
            email="viewer@example.com",
            display_name="Viewer",
            password_hash=hash_password("password"),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Login
        response = await client.post(
            "/api/auth/login",
            json={"username": "viewer_user", "password": "password"},
        )
        assert response.status_code == 200

        # Cannot write
        response = await client.post(
            "/api/bacnet/points/write",
            json={
                "spec": {
                    "address": "192.168.1.1",
                    "obj_type": "analogValue",
                    "instance": 1,
                    "prop": "presentValue",
                },
                "value": 100,
            },
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_operator_can_write_points(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test operator can write BACnet points."""
        # Create operator user and login
        user = await create_user(
            async_session,
            username="operator_user",
            email="operator@example.com",
            display_name="Operator",
            password_hash=hash_password("password"),
            role="operator",
            is_saml_user=False,
        )
        await async_session.commit()

        # Login
        response = await client.post(
            "/api/auth/login",
            json={"username": "operator_user", "password": "password"},
        )
        assert response.status_code == 200

        # Try to write (will fail because BACnet not connected, but passes auth)
        response = await client.post(
            "/api/bacnet/points/write",
            json={
                "spec": {
                    "address": "192.168.1.1",
                    "obj_type": "analogValue",
                    "instance": 1,
                    "prop": "presentValue",
                },
                "value": 100,
            },
        )
        # Should get 503 (service unavailable) not 403 (forbidden)
        assert response.status_code in [503, 502]

    @pytest.mark.asyncio
    async def test_viewer_cannot_discover(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test viewer cannot trigger discovery."""
        # Create viewer user and login
        user = await create_user(
            async_session,
            username="viewer_user",
            email="viewer@example.com",
            display_name="Viewer",
            password_hash=hash_password("password"),
            role="viewer",
            is_saml_user=False,
        )
        await async_session.commit()

        # Login
        response = await client.post(
            "/api/auth/login",
            json={"username": "viewer_user", "password": "password"},
        )
        assert response.status_code == 200

        # Cannot discover
        response = await client.post("/api/bacnet/discover")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_admin_can_discover(
        self, client: AsyncClient, async_session: AsyncSession
    ):
        """Test admin can trigger discovery."""
        # Create admin user and login
        user = await create_user(
            async_session,
            username="admin_user",
            email="admin@example.com",
            display_name="Admin",
            password_hash=hash_password("password"),
            role="admin",
            is_saml_user=False,
        )
        await async_session.commit()

        # Login
        response = await client.post(
            "/api/auth/login",
            json={"username": "admin_user", "password": "password"},
        )
        assert response.status_code == 200

        # Can discover (will fail because BACnet not connected, but passes auth)
        response = await client.post("/api/bacnet/discover")
        # Should get 503 (service unavailable) not 403 (forbidden)
        assert response.status_code == 503


__all__ = [
    "TestPasswordHashing",
    "TestLocalAuth",
    "TestAuthEndpoints",
    "TestAuthorizationRBAC",
]
