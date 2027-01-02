"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)

from app.api.models.point import PointMenu, PointUpdate, WriteRequest, WriteResult
from app.auth import User, get_current_user
from app.auth.dependencies import get_current_user
from app.db.crud.points import get_point_by_id, insert_point, list_points, update_point
from app.db.engine import AsyncSession, get_db
from app.device.base import DriverManager
from app.point.protocols import AnyPoint, point_registry
from app.point.service import DriverUnavailable, load_target, menu, write
from app.point.writes import (
    InvalidWrite,
    NotAllowed,
    NotFound,
    WriteFailed,
)
from app.trends.menu import actions_for as trend_actions

router = APIRouter(prefix="/api", tags=["points"])
# Roles that may write to equipment. Adjust to the roles your User model uses.
ROLES_THAT_CAN_WRITE = {"operator", "admin"}


@router.get("/points", response_model=list[AnyPoint])
async def get_points_from_db(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List known devices from cache. Requires authentication."""
    return [point_registry.from_db(d) for d in await list_points(db)]


@router.get("/point/{point_id}", response_model=AnyPoint)
async def get_point_by_id_from_db(
    point_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get point details. Requires authentication."""
    point = await get_point_by_id(db, point_id)
    if not point:
        raise HTTPException(status_code=404, detail=f"Point {point_id} not found")

    return point_registry.from_db(point)


@router.post("/point", response_model=AnyPoint)
async def save_point_to_db(
    point: AnyPoint,
    device_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save a point to the database."""
    row = await insert_point(db, point.to_db(), device_id)
    return point_registry.from_db(row)


@router.post("/points", response_model=list[AnyPoint])
async def save_points_to_db(
    points: list[AnyPoint],
    device_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save multiple points to the database."""
    rows = [await insert_point(db, point.to_db(), device_id) for point in points]
    return [point_registry.from_db(row) for row in rows]


@router.patch("/point/{point_id}", response_model=AnyPoint)
async def update_point_in_db(
    point_id: int,
    point: PointUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a point in the database."""
    print(point)
    row = await update_point(
        db,
        point_id,
        name=point.name,
        state_text=point.state_text,
        units=point.units,
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Point {point_id} not found")
    return point_registry.from_db(row)


def can_write(user) -> bool:
    role = getattr(user, "role", None)
    role = getattr(role, "value", role)  # works for plain strings and Enum roles
    return (
        str(role).lower() in ROLES_THAT_CAN_WRITE
    )  # no role at all -> "none" -> False


def _actor(user) -> str:
    for attribute in ("username", "email", "name", "id"):
        value = getattr(user, attribute, None)
        if value:
            return str(value)
    return "unknown"


# async def require_operator(user=Depends(get_current_user)):
#     if not can_write(user):
#         raise HTTPException(status_code=403, detail="Your role cannot write to points")
#     return user


def get_drivers(request: Request) -> DriverManager:
    return request.app.state.drivers


@router.get("/points/{point_id}/menu", response_model=PointMenu)
async def point_menu(
    point_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    drivers: DriverManager = Depends(get_drivers),
):
    try:
        target = await load_target(db, drivers, point_id)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    info = menu(target, can_write=can_write(user))
    info["actions"] = [*info["actions"], *await trend_actions(db, point_id)]
    return info


@router.post("/points/{point_id}/write", response_model=WriteResult)
async def write_point(
    point_id: int,
    data: WriteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    drivers: DriverManager = Depends(get_drivers),
):
    try:
        target = await load_target(db, drivers, point_id)
        return await write(
            db,
            target,
            release=data.release,
            raw_value=data.value,
            raw_priority=data.priority,
            actor=_actor(user),
        )
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except NotAllowed as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except InvalidWrite as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except DriverUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except WriteFailed as exc:
        raise HTTPException(status_code=502, detail=str(exc))
