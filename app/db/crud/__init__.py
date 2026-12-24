"""Database CRUD operations."""

from app.db.crud.graphics import (
    create_graphic,
    delete_graphic,
    duplicate_graphic,
    get_graphic_by_id,
    get_graphic_by_slug,
    list_graphics,
    toggle_published,
    update_graphic,
)
from app.db.crud.users import (
    activate_user,
    create_user,
    deactivate_user,
    delete_user,
    get_user_by_email,
    get_user_by_id,
    get_user_by_username,
    list_users,
    set_password,
    update_last_login,
    update_user_role,
    update_user_settings,
)

__all__ = [
    # users
    "get_user_by_id",
    "get_user_by_email",
    "get_user_by_username",
    "create_user",
    "update_user_role",
    "update_user_settings",
    "update_last_login",
    "set_password",
    "deactivate_user",
    "activate_user",
    "list_users",
    "delete_user",
    # graphics
    "get_graphic_by_id",
    "get_graphic_by_slug",
    "create_graphic",
    "update_graphic",
    "delete_graphic",
    "duplicate_graphic",
    "list_graphics",
    "toggle_published",
]
