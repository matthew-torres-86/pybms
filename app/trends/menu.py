"""
Adds "Trend" to a point's menu.

The graphics ask GET /api/points/{id}/menu what the user may do with a point, and show one
entry for each action listed. Call actions_for() where that route builds its answer:

    info = service.menu(target, can_write=can_write(user))
    info["actions"] = [*info["actions"], *await trend_menu.actions_for(db, point_id)]
    return info

A point is offered "Trend" when it has a trend extension, enabled or not: either way there
is history to look at. Anyone who can sign in may look; only changing a trend needs a role.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud import trends as crud
from config import get_logger

logger = get_logger(__name__)


async def actions_for(db: AsyncSession, point_id: int) -> list[str]:
    """["trend"] if the point is trended, else []. Never raises: "Trend" is an extra, and a
    problem finding out must not take the rest of the menu (Write) away."""
    try:
        return ["trend"] if await crud.has_trend(db, point_id) else []
    except Exception:
        logger.exception("Could not tell whether point %s is trended", point_id)
        try:
            await db.rollback()  # leave the session usable for whatever the route does next
        except Exception:
            pass
        return []
