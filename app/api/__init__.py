"""FastAPI route handlers."""

from fastapi import APIRouter

from app.api.alarm_routes import router as alarms_router
from app.api.auth_routes import router as auth_router
from app.api.bacnet_routes import router as bacnet_router
from app.api.devices_routes import router as devices_router
from app.api.points_routes import router as points_router
from app.api.trend_routes import router as trends_router
from app.auth.saml import create_saml_router
from app.graphics.graphics_routes import router as graphics_router
from app.graphics.sse_routes import router as sse_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(bacnet_router)
api_router.include_router(devices_router)
api_router.include_router(points_router)
api_router.include_router(graphics_router)
api_router.include_router(sse_router)
api_router.include_router(alarms_router)
api_router.include_router(trends_router)
api_router.include_router(create_saml_router())

__all__ = ["api_router"]
