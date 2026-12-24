"""
FastAPI application factory.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse

from app.api import api_router
from app.bacnet import BACnetDriver
from app.db.engine import dispose_db, init_db
from app.pages import register_page_routes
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
    bacnet_driver = BACnetDriver()

    try:
        await bacnet_driver.start()
    except Exception as e:
        logger.error(f"Failed to start BACnet: {e}")

    app.state.bacnet = bacnet_driver

    yield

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


# Register authenticated page routes
register_page_routes(app, templates)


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
