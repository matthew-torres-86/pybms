"""
Alarm API.

  GET    /api/points/{point_id}/alarms     alarms on a point
  POST   /api/points/{point_id}/alarms     add one (numeric or boolean)
  PATCH  /api/alarms/{alarm_id}            edit one
  DELETE /api/alarms/{alarm_id}            remove one (history is kept)
  GET    /api/alarms/active                everything currently in alarm
  GET    /api/alarms/events                history, newest first (?point_id=&extension_id=&limit=)

`point_id` here is points.id, the integer primary key.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.models.alarm import AlarmCreate, AlarmEventRead, AlarmRead, AlarmUpdate
from app.auth import get_current_user  # adjust, then enable the dependency below
from app.db.crud.alarms import (
    create_alarm,
    get_alarm,
    list_active,
    list_events,
    list_for_point,
)
from app.db.engine import get_db  # adjust to your dependency

router = APIRouter(
    prefix="/api",
    tags=["alarms"],
    # dependencies=[Depends(get_current_user)],  # turn on before deploying: these routes change alarm limits
)


async def _reload_engine(request: Request) -> None:
    """Tell the running engine about a change. Skipped if the engine is not running."""
    engine = getattr(request.app.state, "alarms", None)
    if engine is not None:
        await engine.reload()


@router.get("/points/{point_id}/alarms", response_model=list[AlarmRead])
async def list_point_alarms(
    point_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    return await list_for_point(db, point_id)


@router.post("/points/{point_id}/alarms", response_model=AlarmRead, status_code=201)
async def create_point_alarm(
    point_id: int,
    data: AlarmCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    try:
        ext = await create_alarm(db, point_id, data)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    await _reload_engine(request)
    return ext


@router.patch("/alarms/{alarm_id}", response_model=AlarmRead)
async def update_alarm(
    alarm_id: int,
    data: AlarmUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    ext = await get_alarm(db, alarm_id)
    if ext is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    try:
        ext = await update_alarm(alarm_id, data, request, db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    await _reload_engine(request)
    return ext


@router.delete("/alarms/{alarm_id}", status_code=204)
async def delete_alarm(
    alarm_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    ext = await get_alarm(db, alarm_id)
    if ext is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    await delete_alarm(alarm_id, request)
    await _reload_engine(request)
    return Response(status_code=204)


@router.get("/alarms/active", response_model=list[AlarmRead])
async def active_alarms(
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    return await list_active(db)


@router.get("/alarms/events", response_model=list[AlarmEventRead])
async def alarm_events(
    point_id: int | None = None,
    extension_id: int | None = None,
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    return await list_events(db, point_id, extension_id, limit)
