"""Page routes with authentication."""

from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from app.auth.dependencies import get_current_user
from app.db.models import User
from config import get_logger

logger = get_logger(__name__)


def register_page_routes(app: FastAPI, templates: Jinja2Templates):
    """Register all page routes."""
    
    @app.get("/graphics", tags=["pages"], response_class=HTMLResponse)
    async def graphics_page(
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """Graphics dashboard page. Requires authentication."""
        template = templates.get_template("graphics/dashboard.html")
        return template.render(request=request, user=user)
    
    
    @app.get("/graphics/create", tags=["pages"], response_class=HTMLResponse)
    async def create_graphic_page(
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """Create graphic page. Requires authentication."""
        template = templates.get_template("graphics/create.html")
        return template.render(request=request, user=user)
    
    
    @app.get("/graphics/published", tags=["pages"], response_class=HTMLResponse)
    async def published_graphics_page(
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """View all published graphics. Requires authentication."""
        template = templates.get_template("graphics/published.html")
        return template.render(request=request, user=user)

    @app.get("/graphics/{graphic_id}", tags=["pages"], response_class=HTMLResponse)
    async def view_graphic_page(
        graphic_id: int,
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """View graphic page with widgets and real-time data. Requires authentication."""
        template = templates.get_template("graphics/viewer.html")
        return template.render(request=request, user=user, graphic_id=graphic_id)
    
    
    @app.get("/graphics/edit/{graphic_id}", tags=["pages"], response_class=HTMLResponse)
    async def edit_graphic_page(
        graphic_id: int,
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """Edit graphic page. Requires authentication."""
        template = templates.get_template("graphics/editor.html")
        return template.render(request=request, user=user, graphic_id=graphic_id)
    
    
    @app.get("/graphics/view/{slug}", tags=["pages"], response_class=HTMLResponse)
    async def view_graphic_by_slug(
        slug: str,
        request: Request,
    ):
        """View published graphic by slug (public)."""
        template = templates.get_template("graphics/view-by-slug.html")
        return template.render(request=request, slug=slug)
    
    
    @app.get("/devices", tags=["pages"], response_class=HTMLResponse)
    async def devices_page(
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """Devices page. Requires authentication."""
        template = templates.get_template("devices.html")
        return template.render(request=request, user=user)
    
    
    
    @app.get("/live-demo", tags=["pages"], response_class=HTMLResponse)
    async def live_demo_page(
        request: Request,
        user: User = Depends(get_current_user),
    ):
        """Live graphics demo page with real-time data binding."""
        template = templates.get_template("graphics/live-demo.html")
        return template.render(request=request, user=user)


__all__ = ["register_page_routes"]
