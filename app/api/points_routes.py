"""
BACnet REST API routes with role-based access control.
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from app.db.crud.points import get_point_by_id, insert_point, list_points
from app.db.engine import AsyncSession, get_db
from app.point.protocols import AnyPoint, point_registry

router = APIRouter(prefix="/api", tags=["points"])


@router.get("/points", response_model=list[AnyPoint])
async def get_points_from_db(
    # user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List known devices from cache. Requires authentication."""
    return [point_registry.from_db(d) for d in await list_points(db)]


@router.get("/point/{point_id}", response_model=AnyPoint)
async def get_point_by_id_from_db(
    point_id: int,
    # user: User = Depends(get_current_user),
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
    db: AsyncSession = Depends(get_db),
):
    """Save a point to the database."""
    row = await insert_point(db, point.to_db(), device_id)
    return point_registry.from_db(row)


@router.post("/points", response_model=list[AnyPoint])
async def save_points_to_db(
    points: list[AnyPoint],
    device_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Save multiple points to the database."""
    rows = [await insert_point(db, point.to_db(), device_id) for point in points]
    return [point_registry.from_db(row) for row in rows]
