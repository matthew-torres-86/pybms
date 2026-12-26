"""
FastAPI application factory.
"""

import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse

from app.alarm.engine import AlarmEngine
from app.api import api_router
from app.bacnet import BACnetDriver
from app.bacnet.tasks.poller import Poller
from app.db.engine import AsyncSessionLocal, dispose_db, init_db
from app.device.base import DriverManager
from app.graphics.sse_routes import PointBus
from app.settings import get_settings
from config import get_logger

logger = get_logger(__name__)


async def startup():
    """Startup event - initialize database and BACnet."""
    logger.info("dart-bms startup")
    await init_db()


async def shutdown():
    """Shutdown event - cleanup."""
    logger.info("dart-bms shutdown")
    await dispose_db()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan context manager."""
    await startup()

    # Initialize BACnet manager
    settings = get_settings()
    bus = PointBus()
    drivers = DriverManager()

    logger.info("Initializing BACnet driver")
    bacnet_driver = BACnetDriver()
    drivers.add(bacnet_driver)
    await drivers.start_all()

    logger.info("Starting poller")
    poller = Poller(AsyncSessionLocal, drivers, interval=10.0, bus=bus)
    poller_task = asyncio.create_task(poller.run(), name="poller")

    alarms = AlarmEngine(AsyncSessionLocal)
    await alarms.start(bus)

    app.state.alarms = alarms
    app.state.bacnet = bacnet_driver
    app.state.drivers = drivers
    app.state.bus = bus

    yield

    poller_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await poller_task
    await bacnet_driver.stop()
    await shutdown()


# Create app
app = FastAPI(
    title="bms-lite",
    description="A Lightweight, API-first Building Management System",
    version="0.1.0",
    lifespan=lifespan,
)

# Get settings
settings = get_settings()

# Add SessionMiddleware
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    session_cookie="session",
    max_age=86400,  # 24 hours
    path="/",
    domain=None,
    https_only=settings.environment != "dev",
    same_site="lax",
)

# Include API routers
app.include_router(api_router)


# Health check endpoint
@app.get("/health", tags=["system"])
async def health():
    """Health check endpoint for load balancers and monitoring."""
    try:
        bacnet_status = "connected" if app.state.bacnet.is_connected else "disconnected"
    except AttributeError:
        bacnet_status = "not_initialized"

    return {
        "status": "ok",
        "bacnet": bacnet_status,
        "db": "ok",
        "version": "0.1.0",
    }


# Static files
try:
    app.mount("/static", StaticFiles(directory="app/frontend/static"), name="static")
except RuntimeError as e:
    logger.warning(f"Static files not mounted: {e}")


# Jinja2 template engine
templates = Jinja2Templates(directory="app/frontend/templates")


# Root page
@app.get("/", tags=["pages"], response_class=HTMLResponse)
async def home(request: Request):
    """Home page."""
    template = templates.get_template("home.html")
    return template.render(request=request)


# Login page
@app.get("/login", tags=["pages"], response_class=HTMLResponse)
async def login_page(request: Request):
    """Login page."""
    template = templates.get_template("login.html")
    return template.render(request=request)


def main():
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=settings.app_port,
        log_level=settings.log_level.lower(),
        reload=True,
    )


if __name__ == "__main__":
    main()
