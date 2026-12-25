"""
Serves the graphics folder.

  GET /graphics                 list of available graphics
  GET /graphics/{name}          graphics/html/{name}.html, with every <point>
                                tag already filled in with its current value
  GET /graphics/{asset path}    svg / css / js / images from the folder

Mounting at /graphics (not /api/graphics) matters: a page served at
/graphics/ahu1 resolves its relative links to /graphics/svg/... and
/graphics/graphic.js, which match the folder layout:

  graphics/html/graphic.html  graphic.js  graphic.css
  graphics/svg/AirSystems/...

Values are rendered into the HTML on the server so the page is complete on first
paint and without JavaScript. graphic.js then keeps them live over the SSE stream.
"""

import html
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud.points import get_points_by_point_ids  # your get_points_by_point_ids

# from app.auth import get_current_user  # adjust: import it from wherever your other routes do
from app.db.engine import get_db  # adjust likewise
from config import get_logger

logger = get_logger(__name__)

# Edit this one line if your graphics folder lives somewhere else (e.g. app/graphics).
GRAPHICS_DIR = (Path(__file__).resolve().parents[1] / "graphics").resolve()
HTML_DIR = GRAPHICS_DIR / "html"

if not GRAPHICS_DIR.is_dir():
    logger.warning("Graphics folder not found: %s", GRAPHICS_DIR)

# ONLY these file types are ever served. The folder also holds widgets.py,
# models.py and __pycache__, which must never be downloadable.
ASSET_TYPES = {
    ".svg": "image/svg+xml",
    ".css": "text/css",
    ".js": "text/javascript",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}

router = APIRouter(
    prefix="/graphics",
    tags=["graphics"],
    # dependencies=[Depends(get_current_user)],  # pages AND assets require login
)

# ---- <point> tag rendering --------------------------------------------------

POINT_TAG = re.compile(r"<point\b(?P<attrs>[^>]*)>(?P<body>.*?)</point>", re.I | re.S)
ID_ATTR = re.compile(r"""(?<![\w-])id\s*=\s*["']([^"']+)["']""", re.I)
DECIMALS_ATTR = re.compile(r"""(?<![\w-])decimals\s*=\s*["'](\d+)["']""", re.I)
CLASS_ATTR = re.compile(r"""(?<![\w-])(class\s*=\s*["'])""", re.I)


def _format(value, decimals: int) -> str:
    """Mirror show() in graphic.js."""
    if value is None:
        return "—"
    if isinstance(value, bool):  # before int: bool is a subclass of int
        return "On" if value else "Off"
    if isinstance(value, (int, float)):
        return f"{value:,.{decimals}f}"
    return html.escape(str(value))


def _add_class(attrs: str, name: str) -> str:
    if CLASS_ATTR.search(attrs):
        return CLASS_ATTR.sub(rf"\1{name} ", attrs, count=1)
    return f'{attrs} class="{name}"'


def _point_ids(page: str) -> set[int]:
    ids = set()
    for tag in POINT_TAG.finditer(page):
        match = ID_ATTR.search(tag["attrs"])
        if match:
            ids.add(int(match[1]))
    return ids


def render_points(page: str, points: dict) -> str:
    """Fill every <point id="..."> with its current value. `points` maps point_id -> Point row."""

    def fill(tag: re.Match) -> str:
        attrs = tag["attrs"]
        id_match = ID_ATTR.search(attrs)
        if not id_match:
            return tag[0]

        point = points.get(int(id_match[1]))
        # Same rule as the stream: a bad or never-read point shows no value
        value = (
            point.present_value if point is not None and point.status == "OK" else None
        )
        decimals_match = DECIMALS_ATTR.search(attrs)
        decimals = int(decimals_match[1]) if decimals_match else 1

        if value is None:
            attrs = _add_class(attrs, "bad")
        return f"<point{attrs}>{_format(value, decimals)}</point>"

    return POINT_TAG.sub(fill, page)


# ---- file lookup --------------------------------------------------------------


def _safe(base: Path, relative: str) -> Path:
    """Resolve `relative` under `base`; 404 for traversal, symlink escapes or non-files."""
    candidate = (base / relative).resolve()
    if not candidate.is_relative_to(base) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return candidate


def _static(path: str) -> FileResponse:
    suffix = Path(path).suffix.lower()
    media_type = ASSET_TYPES.get(suffix)
    if media_type is None:
        raise HTTPException(status_code=404, detail="Not found")

    # graphic.css / graphic.js live in html/; svg/ lives beside it
    for base in (HTML_DIR, GRAPHICS_DIR):
        try:
            file = _safe(base, path)
        except HTTPException:
            continue
        # no-cache = always revalidate (cheap 304 via ETag), so edits show up immediately
        return FileResponse(
            file, media_type=media_type, headers={"Cache-Control": "no-cache"}
        )
    raise HTTPException(status_code=404, detail="Not found")


# ---- routes ---------------------------------------------------------------------


@router.get("")
async def list_graphics() -> list[dict[str, str]]:
    if not HTML_DIR.is_dir():
        return []
    return [
        {"name": p.stem, "url": f"/graphics/{p.stem}"}
        for p in sorted(HTML_DIR.glob("*.html"))
    ]


@router.get("/{path:path}")
async def serve_graphics(path: str, db: AsyncSession = Depends(get_db)):
    if path == "":  # /graphics/
        return await list_graphics()

    if Path(path).suffix.lower() in ("", ".html"):
        name = path.removesuffix(".html")
        page = _safe(HTML_DIR, f"{name}.html").read_text(encoding="utf-8")

        rows = await get_points_by_point_ids(db, sorted(_point_ids(page)))
        points = {p.id: p for p in rows}
        return HTMLResponse(
            render_points(page, points),
            headers={"Cache-Control": "no-store"},  # values change every few seconds
        )

    return _static(path)
