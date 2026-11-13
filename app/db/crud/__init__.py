"""Database CRUD operations."""

from app.db.crud.users import (
    get_user_by_id,
    get_user_by_email,
    get_user_by_username,
    create_user,
    update_user_role,
    update_user_settings,
    update_last_login,
    set_password,
    deactivate_user,
    activate_user,
    list_users,
    delete_user,
)

from app.db.crud.graphics import (
    get_graphic_by_id,
    get_graphic_by_slug,
    create_graphic,
    update_graphic,
    delete_graphic,
    duplicate_graphic,
    list_graphics,
    toggle_published,
)

from app.db.crud.history import (
    bulk_insert_history,
    query_history,
    delete_old_history,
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
    # history
    "bulk_insert_history",
    "query_history",
    "delete_old_history",
]
