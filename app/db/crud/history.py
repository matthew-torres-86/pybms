"""
Point history CRUD operations.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PointHistory


async def bulk_insert_history(
    db: AsyncSession,
    point_id: str,
    records: list[tuple[datetime, float | str]],
) -> int:
    """Bulk insert point history records."""
    if not records:
        return 0
    
    history_objects = [
        PointHistory(
            point_id=point_id,
            value_numeric=value if isinstance(value, (int, float)) else None,
            value_text=str(value) if not isinstance(value, (int, float)) else None,
            timestamp=timestamp,
        )
        for timestamp, value in records
    ]
    
    db.add_all(history_objects)
    await db.flush()
    return len(history_objects)


async def query_history(
    db: AsyncSession,
    point_id: str,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    limit: int = 100,
) -> list[PointHistory]:
    """Query point history with optional date range."""
    query = select(PointHistory).where(PointHistory.point_id == point_id)
    
    if start is not None:
        query = query.where(PointHistory.timestamp >= start)
    if end is not None:
        query = query.where(PointHistory.timestamp <= end)
    
    query = query.order_by(PointHistory.timestamp.desc()).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


async def delete_old_history(
    db: AsyncSession,
    retention_days: int = 90,
) -> int:
    """Delete point history older than retention period."""
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    result = await db.execute(
        delete(PointHistory).where(PointHistory.timestamp < cutoff)
    )
    await db.flush()
    return result.rowcount
