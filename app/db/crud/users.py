"""
User CRUD operations.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import User


async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
    """Get user by ID."""
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    """Get user by email."""
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_username(db: AsyncSession, username: str) -> Optional[User]:
    """Get user by username."""
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    email: Optional[str] = None,
    username: Optional[str] = None,
    display_name: str = "",
    password_hash: Optional[str] = None,
    role: str = "viewer",
    is_saml_user: bool = True,
) -> User:
    """Create a new user."""
    user = User(
        email=email,
        username=username,
        display_name=display_name or (email or username or "User"),
        password_hash=password_hash,
        role=role,
        is_saml_user=is_saml_user,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def update_user_role(db: AsyncSession, user_id: int, role: str) -> Optional[User]:
    """Update user role."""
    user = await get_user_by_id(db, user_id)
    if user:
        user.role = role
        await db.flush()
        await db.refresh(user)
    return user


async def update_user_settings(
    db: AsyncSession,
    user_id: int,
    theme: Optional[str] = None,
    timezone: Optional[str] = None,
    landing_graphic_id: Optional[int] = None,
) -> Optional[User]:
    """Update user settings."""
    user = await get_user_by_id(db, user_id)
    if user:
        if theme is not None:
            user.theme = theme
        if timezone is not None:
            user.timezone = timezone
        if landing_graphic_id is not None:
            user.landing_graphic_id = landing_graphic_id
        await db.flush()
        await db.refresh(user)
    return user


async def update_last_login(db: AsyncSession, user_id: int) -> Optional[User]:
    """Update user last login timestamp."""
    user = await get_user_by_id(db, user_id)
    if user:
        user.last_login = datetime.utcnow()
        await db.flush()
        await db.refresh(user)
    return user


async def set_password(
    db: AsyncSession, user_id: int, password_hash: str
) -> Optional[User]:
    """Set user password hash."""
    user = await get_user_by_id(db, user_id)
    if user:
        user.password_hash = password_hash
        await db.flush()
        await db.refresh(user)
    return user


async def deactivate_user(db: AsyncSession, user_id: int) -> Optional[User]:
    """Deactivate a user."""
    user = await get_user_by_id(db, user_id)
    if user:
        user.is_active = False
        await db.flush()
        await db.refresh(user)
    return user


async def activate_user(db: AsyncSession, user_id: int) -> Optional[User]:
    """Activate a user."""
    user = await get_user_by_id(db, user_id)
    if user:
        user.is_active = True
        await db.flush()
        await db.refresh(user)
    return user


async def list_users(
    db: AsyncSession,
    skip: int = 0,
    limit: int = 100,
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
) -> list[User]:
    """List users with optional filters."""
    query = select(User)

    if role is not None:
        query = query.where(User.role == role)
    if is_active is not None:
        query = query.where(User.is_active == is_active)

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def delete_user(db: AsyncSession, user_id: int) -> bool:
    """Hard delete a user."""
    user = await get_user_by_id(db, user_id)
    if user:
        await db.delete(user)
        await db.flush()
        return True
    return False


# Alias for SAML JIT provisioning
update_user_last_login = update_last_login
