"""FastAPI dependency functions for authentication and authorization."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud.users import get_user_by_id
from app.db.engine import get_db
from app.db.models.user import User

# Role hierarchy: viewer < operator < admin
ROLE_ORDER = {"viewer": 0, "operator": 1, "admin": 2}


async def get_current_user(
    request: Request, db: AsyncSession = Depends(get_db)
) -> User:
    """Get the currently authenticated user from session.

    Raises:
        HTTPException: 401 if not authenticated or user inactive
    """
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    user = await get_user_by_id(db, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    return user


def require_role(minimum_role: str):
    """Create a dependency that requires a minimum role.

    Args:
        minimum_role: 'viewer', 'operator', or 'admin'

    Returns:
        Dependency function that checks role hierarchy

    Raises:
        HTTPException: 403 if user role is insufficient
    """

    async def _require_role(user: User = Depends(get_current_user)) -> User:
        user_level = ROLE_ORDER.get(user.role, -1)
        min_level = ROLE_ORDER.get(minimum_role, -1)

        if user_level < min_level:
            raise HTTPException(status_code=403, detail="Insufficient permissions")

        return user

    return _require_role


# Convenience dependency factories
async def require_auth(user: User = Depends(get_current_user)) -> User:
    """Dependency that requires authentication."""
    return user


async def require_operator(user: User = Depends(require_role("operator"))) -> User:
    """Dependency that requires operator role or higher."""
    return user


async def require_admin(user: User = Depends(require_role("admin"))) -> User:
    """Dependency that requires admin role."""
    return user


ROLES_THAT_CAN_DISCOVER_DEVICES = {"admin"}


def can_discover_devices(user) -> bool:
    role = getattr(user, "role", None)
    role = getattr(role, "value", role)  # plain strings and Enum roles both work
    return (
        str(role).lower() in ROLES_THAT_CAN_DISCOVER_DEVICES
    )  # no role at all -> False


ROLES_THAT_CAN_EDIT_DEVICES = {"admin"}


def can_edit_devices(user) -> bool:
    role = getattr(user, "role", None)
    role = getattr(role, "value", role)  # plain strings and Enum roles both work
    return str(role).lower() in ROLES_THAT_CAN_EDIT_DEVICES  # no role at all -> False


def actor(user) -> str:
    """Who to name in the log."""
    for attribute in ("username", "email", "name", "id"):
        value = getattr(user, attribute, None)
        if value:
            return str(value)
    return "unknown"


ROLES_THAT_CAN_DISCOVER_POINTS = {
    "admin"
}  # searching the network and adding points to the database


def can_discover_points(user) -> bool:
    role = getattr(user, "role", None)
    role = getattr(role, "value", role)
    return str(role).lower() in ROLES_THAT_CAN_DISCOVER_POINTS
