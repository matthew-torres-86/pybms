"""Local username/password authentication with bcrypt hashing."""

import bcrypt
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud.users import get_user_by_username


def hash_password(password: str) -> str:
    """Hash a password using bcrypt.

    Note: bcrypt has a 72-byte limit for passwords. We truncate longer passwords.
    """
    # Truncate to 72 bytes (bcrypt's maximum)
    password_bytes = password[:72].encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its bcrypt hash."""
    # Truncate to 72 bytes for consistency with hashing
    password_bytes = plain_password[:72].encode("utf-8")
    hashed_bytes = hashed_password.encode("utf-8")
    return bcrypt.checkpw(password_bytes, hashed_bytes)


async def authenticate_local_user(db: AsyncSession, username: str, password: str):
    """Authenticate a user by username and password.

    Returns the User object if authentication succeeds, None otherwise.
    """
    user = await get_user_by_username(db, username)
    if not user:
        return None
    if not str(user.password_hash):
        # User authenticated via SAML, no local password
        return None
    if not verify_password(password, str(user.password_hash)):
        return None
    return user
