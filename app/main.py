"""
FastAPI application factory.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse

from app.settings import get_settings
from config import get_logger

logger = get_logger(__name__)


async def startup():
    """Startup event - placeholder for future initialization."""
    logger.info("dart-bms startup")


async def shutdown():
    """Shutdown event - placeholder for cleanup."""
    logger.info("dart-bms shutdown")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan context manager."""
    await startup()
    yield
    await shutdown()


# Create app
app = FastAPI(
    title="dart-bms",
    description="Dartmouth Building Management System",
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


# Health check endpoint
@app.get("/health", tags=["system"])
async def health():
    """Health check endpoint for load balancers and monitoring."""
    return {
        "status": "ok",
        "bacnet": "not_initialized",
        "db": "not_initialized",
        "version": "0.1.0",
    }


# Static files
try:
    app.mount("/static", StaticFiles(directory="frontend/static"), name="static")
except RuntimeError as e:
    logger.warning(f"Static files not mounted: {e}")


# Jinja2 template engine
templates = Jinja2Templates(directory="frontend/templates")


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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=settings.app_port,
        log_level=settings.log_level.lower(),
    )
