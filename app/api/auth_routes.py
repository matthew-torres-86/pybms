"""Authentication routes for local login, logout, and password management."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.local import authenticate_local_user, hash_password, verify_password
from app.auth.dependencies import get_current_user, require_admin
from app.db.crud.users import (
    get_user_by_id,
    set_password,
    update_user_last_login,
)
from app.db.engine import get_db
from app.db.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LocalLoginRequest(BaseModel):
    """Request body for local login."""

    username: str
    password: str


class PasswordChangeRequest(BaseModel):
    """Request body for password change."""

    old_password: str
    new_password: str


class PasswordResetRequest(BaseModel):
    """Request body for admin password reset."""

    new_password: str


class UserResponse(BaseModel):
    """Response model for user info."""

    id: int
    email: str
    username: str | None
    display_name: str
    role: str
    is_saml_user: bool
    is_active: bool

    class Config:
        from_attributes = True


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(user: User = Depends(get_current_user)):
    """Get current authenticated user info."""
    return user


@router.post("/login")
async def local_login(
    request: Request, credentials: LocalLoginRequest, db: AsyncSession = Depends(get_db)
):
    """Authenticate user with username and password.

    Sets session['user_id'] on successful authentication.
    """
    user = await authenticate_local_user(db, credentials.username, credentials.password)

    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    if not user.is_active:
        raise HTTPException(status_code=401, detail="User account is inactive")

    # Update last login and set session
    await update_user_last_login(db, user.id)
    request.session["user_id"] = str(user.id)
    request.session["email"] = user.email

    # Return redirect to home or redirect header in response
    return {"success": True, "message": "Logged in successfully", "user_id": user.id}


@router.post("/logout")
async def logout(request: Request):
    """Clear session and log out user."""
    request.session.clear()
    return {"success": True, "message": "Logged out successfully"}


@router.post("/password")
async def change_password(
    request: Request,
    body: PasswordChangeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Change current user's password.

    Requires old password verification.
    """
    if not user.password_hash:
        raise HTTPException(
            status_code=400,
            detail="Password change not available for SAML users",
        )

    # Verify old password
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect password")

    # Hash new password and update
    new_hash = hash_password(body.new_password)
    await set_password(db, user.id, new_hash)

    return {"success": True, "message": "Password changed successfully"}


@router.post("/password/{user_id}")
async def admin_reset_password(
    user_id: int,
    body: PasswordResetRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin endpoint to reset another user's password.

    Requires admin role.
    """
    target_user = await get_user_by_id(db, user_id)

    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    # Hash new password and update
    new_hash = hash_password(body.new_password)
    await set_password(db, user_id, new_hash)

    return {"success": True, "message": f"Password reset for user {target_user.email}"}


__all__ = ["router"]
