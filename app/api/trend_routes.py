"""
Trend API.

  GET    /api/trends                              every trend extension
  GET    /api/trends/status                       what the engine is doing (points, buffered, written ...)
  GET    /api/points/{point_id}/trend             a point's trend, with when it first and last recorded
  POST   /api/points/{point_id}/trend             start trending a point
  PATCH  /api/points/{point_id}/trend             enable or disable it, or replace its config
  DELETE /api/points/{point_id}/trend             stop trending (history is kept; ?purge=true deletes it too)
  GET    /api/points/{point_id}/trend/samples     the recorded data (?start=&end=&bucket_s=&limit=)
  DELETE /api/points/{point_id}/trend/samples     delete a point's recorded history (whether or not it is still trended)

`point_id` here is points.id, the integer primary key. Reading needs a login; changing a
trend needs a role in ROLES_THAT_CAN_CONFIGURE_TRENDS, since it decides what is kept.

Samples come back raw (every recorded sample) or, with bucket_s, summarised in stretches of
that many seconds: average, lowest, highest and count, which is what a chart of a long
period wants. The range defaults to the last 24 hours.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user  # adjust to wherever your dependency lives
from app.db.crud import trends as crud
from app.db.engine import get_db  # adjust likewise
from app.trends import window
from app.trends.schemas import (
    BucketPoint,
    SamplePoint,
    TrendCreate,
    TrendData,
    TrendDetail,
    TrendRead,
    TrendUpdate,
)
from config import get_logger

logger = get_logger(__name__)

# Who may change what is recorded. Adjust to the roles your User model uses.
ROLES_THAT_CAN_CONFIGURE_TRENDS = {"admin"}


def can_configure_trends(user) -> bool:
    role = getattr(user, "role", None)
    role = getattr(role, "value", role)  # plain strings and Enum roles both work
    return (
        str(role).lower() in ROLES_THAT_CAN_CONFIGURE_TRENDS
    )  # no role at all -> False


def _actor(user) -> str:
    for attribute in ("username", "email", "name", "id"):
        value = getattr(user, attribute, None)
        if value:
            return str(value)
    return "unknown"


async def require_trend_editor(user=Depends(get_current_user)):
    if not can_configure_trends(user):
        raise HTTPException(status_code=403, detail="Your role cannot change trends")
    return user


router = APIRouter(
    prefix="/api", tags=["trends"], dependencies=[Depends(get_current_user)]
)


def _engine(request: Request):
    return getattr(request.app.state, "trends", None)


def _store(request: Request):
    store = getattr(request.app.state, "trend_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="The trend database is not running")
    return store


async def _reload_engine(request: Request) -> None:
    """Tell the running engine about a change. Skipped if the engine is not running."""
    engine = _engine(request)
    if engine is not None:
        await engine.reload()


async def _get_or_404(db: AsyncSession, point_id: int):
    ext = await crud.get_for_point(db, point_id)
    if ext is None:
        raise HTTPException(status_code=404, detail=f"Point {point_id} has no trend")
    return ext


@router.get("/trends", response_model=list[TrendRead])
async def list_trends(db: AsyncSession = Depends(get_db)):
    return await crud.list_all(db)


@router.get("/trends/status")
async def trend_status(request: Request):
    engine = _engine(request)
    if engine is None:
        raise HTTPException(status_code=503, detail="The trend engine is not running")
    return engine.stats()


@router.get("/points/{point_id}/trend", response_model=TrendDetail)
async def get_trend(
    point_id: int, request: Request, db: AsyncSession = Depends(get_db)
):
    detail = TrendDetail.model_validate(await _get_or_404(db, point_id))
    store = getattr(request.app.state, "trend_store", None)
    if store is not None:
        try:
            bounds = await store.bounds(point_id)
        except (
            Exception
        ):  # the trend is still there to see when the timeseries database is not
            logger.warning(
                "Could not read the trend bounds of point %s", point_id, exc_info=True
            )
        else:
            if bounds is not None:
                detail.first_sample, detail.last_sample = bounds
    return detail


@router.post("/points/{point_id}/trend", response_model=TrendRead, status_code=201)
async def create_trend(
    point_id: int,
    data: TrendCreate,
    request: Request,
    user=Depends(require_trend_editor),
    db: AsyncSession = Depends(get_db),
):
    try:
        ext = await crud.create(db, point_id, data)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except crud.TrendExists as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    await _reload_engine(request)
    logger.warning(
        "TREND CONFIG by=%s point=%s created config=%s enabled=%s",
        _actor(user),
        point_id,
        ext.config,
        ext.enabled,
    )
    return ext


@router.patch("/points/{point_id}/trend", response_model=TrendRead)
async def update_trend(
    point_id: int,
    data: TrendUpdate,
    request: Request,
    user=Depends(require_trend_editor),
    db: AsyncSession = Depends(get_db),
):
    ext = await crud.update(db, await _get_or_404(db, point_id), data)
    await _reload_engine(request)
    logger.warning(
        "TREND CONFIG by=%s point=%s updated config=%s enabled=%s",
        _actor(user),
        point_id,
        ext.config,
        ext.enabled,
    )
    return ext


@router.delete("/points/{point_id}/trend", status_code=204)
async def delete_trend(
    point_id: int,
    request: Request,
    purge: bool = Query(False, description="Also delete the history already recorded"),
    user=Depends(require_trend_editor),
    db: AsyncSession = Depends(get_db),
):
    store = (
        _store(request) if purge else None
    )  # asked to purge but no database to purge: refuse before changing anything
    await crud.delete(db, await _get_or_404(db, point_id))
    await _reload_engine(
        request
    )  # stop recording first, so nothing new arrives during a purge
    logger.warning(
        "TREND CONFIG by=%s point=%s deleted purge=%s", _actor(user), point_id, purge
    )
    if store is not None:
        await _purge(
            request,
            store,
            point_id,
            "The trend was removed, but its history could not be deleted. Delete it with DELETE .../trend/samples.",
        )
    return Response(status_code=204)


async def _purge(request: Request, store, point_id: int, failure: str) -> None:
    engine = _engine(request)
    if engine is not None:
        engine.discard_buffered(
            point_id
        )  # samples still waiting to be written must not come back afterwards
    try:
        await store.delete_point(point_id)
    except Exception:
        logger.exception("Could not purge the trend history of point %s", point_id)
        raise HTTPException(status_code=503, detail=failure)


@router.delete("/points/{point_id}/trend/samples", status_code=204)
async def purge_trend_history(
    point_id: int, request: Request, user=Depends(require_trend_editor)
):
    """Delete everything recorded for a point. If it is still being trended, recording carries on from now."""
    store = _store(request)
    logger.warning(
        "TREND CONFIG by=%s point=%s purged its history", _actor(user), point_id
    )
    await _purge(
        request, store, point_id, "The history could not be deleted. Try again."
    )
    return Response(status_code=204)


@router.get("/points/{point_id}/trend/samples", response_model=TrendData)
async def trend_samples(
    point_id: int,
    request: Request,
    start: datetime | None = Query(
        None, description="Inclusive. Default: 24 hours before `end`"
    ),
    end: datetime | None = Query(None, description="Exclusive. Default: now"),
    bucket_s: int | None = Query(
        None, ge=1, description="Summarise in stretches of this many seconds"
    ),
    limit: int = Query(
        window.DEFAULT_LIMIT,
        ge=1,
        le=window.MAX_LIMIT,
        description="Most raw samples to return",
    ),
):
    store = _store(request)
    try:
        span = window.resolve_window(
            start, end, bucket_s, limit, datetime.now(timezone.utc)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    try:
        if span.bucket_s is None:
            rows = await store.read(
                point_id, span.start, span.end, span.limit + 1
            )  # one more than asked: says if there is more
            truncated, rows = len(rows) > span.limit, rows[: span.limit]
            return TrendData(
                point_id=point_id,
                start=span.start,
                end=span.end,
                bucket_s=None,
                truncated=truncated,
                samples=[SamplePoint(time=t, value=v) for t, v in rows],
            )
        buckets = await store.read_buckets(
            point_id, span.start, span.end, span.bucket_s, window.MAX_BUCKETS
        )
        return TrendData(
            point_id=point_id,
            start=span.start,
            end=span.end,
            bucket_s=span.bucket_s,
            truncated=False,
            buckets=[
                BucketPoint(time=b.time, avg=b.avg, min=b.min, max=b.max, count=b.count)
                for b in buckets
            ],
        )
    except Exception:
        logger.exception("Could not read trend data for point %s", point_id)
        raise HTTPException(
            status_code=503, detail="The trend database could not be read"
        )
