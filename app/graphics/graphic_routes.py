"""
Serves the graphics folder, and edits it.

  GET  /graphics                      list of available graphics
  GET  /graphics/{name}               graphics/html/{name}.html, with every <point>
                                      tag already filled in with its current value
  GET  /graphics/{asset path}         svg / css / js / images from the folder

  POST /graphics                      create a new, empty graphic; the body's `path`
                                      ("building-a/floor-2/ahu1") also creates the folders
  POST /graphics/{path}/points        add a live point to a graphic
  POST /graphics/{path}/images        add an image to a graphic

A graphic's path is its file under graphics/html/ without ".html", and its URL
under /graphics/. New pages carry <base href="/graphics/"> so their relative
js/css/svg links work however deep they are.

Mounting at /graphics (not /api/graphics) matters: a page served at
/graphics/ahu1 resolves its relative links to /graphics/svg/... and
/graphics/graphic.js, which match the folder layout:

  graphics/html/graphic.html  graphic.js  graphic.css
  graphics/svg/AirSystems/...

Values are rendered into the HTML on the server so the page is complete on first
paint and without JavaScript. graphic.js then keeps them live over the SSE stream.

The POST routes rewrite files on disk, so they ALWAYS require login (see
EDITOR_ONLY), whatever you decide for the read routes.
"""

import asyncio
import html
import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

# REQUIRED by the write routes below. Adjust the import path to wherever your
# other routes get it. If the path is wrong the app fails to start, which is
# the safe way to fail.
from app.auth import get_current_user
from app.db.crud.points import get_points_by_point_ids  # your get_points_by_point_ids
from app.db.engine import get_db  # adjust likewise
from app.graphics import editor, layout
from app.point.state_text import state_label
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

# <point> / <img> edits require login even if the read routes above do not.
EDITOR_ONLY = [Depends(get_current_user)]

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

        # A point with state text shows its words ("Running"), not On/Off or a number
        text = state_label(point.config, value) if point is not None else None
        if text:
            attrs = _add_class(attrs, "state")
            return f"<point{attrs}>{html.escape(text)}</point>"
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


def _graphic_paths() -> list[str]:
    """Every graphic, as "building-a/floor-2/ahu1". Partials such as _header.html are not graphics."""
    if not HTML_DIR.is_dir():
        return []
    paths = (
        p.relative_to(HTML_DIR).with_suffix("").as_posix()
        for p in HTML_DIR.rglob("*.html")
    )
    return sorted(p for p in paths if not layout.is_partial(p))


def _header_for(name: str, page: str) -> str | None:
    """The shared header, filled in for this page. None if there is no _header.html."""
    partial = HTML_DIR / layout.HEADER_FILE
    if not partial.is_file():
        return None
    return layout.fill_header(
        partial.read_text(encoding="utf-8"),
        title=layout.page_title(page),
        nav=layout.nav_html(_graphic_paths(), current=name, base=GRAPHICS_URL),
    )


@router.get("")
async def list_graphics() -> list[dict[str, str]]:
    return [{"path": p, "url": f"/graphics/{p}"} for p in _graphic_paths()]


@router.get("/{path:path}")
async def serve_graphics(path: str, db: AsyncSession = Depends(get_db)):
    if path == "":  # /graphics/
        return await list_graphics()

    if Path(path).suffix.lower() in ("", ".html"):
        name = path.removesuffix(".html")
        if layout.is_partial(name):  # _header.html and friends are furniture, not pages
            raise HTTPException(status_code=404, detail="Not found")
        page = _safe(HTML_DIR, f"{name}.html").read_text(encoding="utf-8")

        rows = await get_points_by_point_ids(db, sorted(_point_ids(page)))
        points = {p.id: p for p in rows}
        return HTMLResponse(
            # values first, then the shared header around the finished page
            layout.apply_layout(render_points(page, points), _header_for(name, page)),
            headers={"Cache-Control": "no-store"},  # values change every few seconds
        )

    return _static(path)


# =============================================================================
# Editing: create a graphic, add a point, add an image
#
# These are POST routes, so they never collide with the GET catch-all above.
# Each one edits the page's HTML text through app/graphics/editor.py, which
# keeps the file plain and hand-editable.
# =============================================================================

NO_CONTROL_CHARS = r"^[^\x00-\x1f\x7f]*$"
IMAGE_SUFFIXES = {".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp"}
GRAPHICS_URL = (
    "/graphics/"  # where this router is mounted; written into new pages as <base href>
)

# One edit at a time. Two requests changing the same file would otherwise read
# the same old text and the second write would silently erase the first.
_edit_lock = asyncio.Lock()


class GraphicCreate(BaseModel):
    # Folders and name: "building-a/floor-2/ahu1" becomes
    # graphics/html/building-a/floor-2/ahu1.html, served at /graphics/building-a/floor-2/ahu1
    path: str = Field(max_length=editor.MAX_PATH_LENGTH)
    title: str | None = Field(None, max_length=120, pattern=NO_CONTROL_CHARS)

    @field_validator("path")
    @classmethod
    def _valid_path(cls, value: str) -> str:
        return editor.normalize_graphic_path(value)  # a ValueError becomes a 422


class PointPlacement(BaseModel):
    point_id: int = Field(ge=1)  # points.id
    x: int = Field(ge=0, le=20000)
    y: int = Field(ge=0, le=20000)
    # Omitted label/units fall back to the point's own name/units, if it has them
    label: str | None = Field(None, max_length=64, pattern=NO_CONTROL_CHARS)
    units: str | None = Field(None, max_length=16, pattern=NO_CONTROL_CHARS)
    decimals: int | None = Field(None, ge=0, le=6)


class ImagePlacement(BaseModel):
    # Path inside the graphics folder, e.g. "svg/AirSystems/Filters/Filter-50.svg"
    src: str = Field(max_length=300, pattern=NO_CONTROL_CHARS)
    x: int = Field(ge=0, le=20000)
    y: int = Field(ge=0, le=20000)
    width: int | None = Field(None, ge=1, le=20000)
    height: int | None = Field(None, ge=1, le=20000)
    alt: str | None = Field(None, max_length=100, pattern=NO_CONTROL_CHARS)


def _graphic_file(graphic: str) -> Path:
    """An existing page's file, or 404. Validating every segment keeps it inside html/."""
    try:
        editor.normalize_graphic_path(graphic)
    except ValueError:
        raise HTTPException(status_code=404, detail="Graphic not found")
    return _safe(HTML_DIR, f"{graphic}.html")


def _graphic_target(graphic: str) -> Path:
    """Where a NEW page would go. Refuses anything that resolves outside html/,
    for example through a symlinked folder."""
    target = (HTML_DIR / f"{graphic}.html").resolve()
    if not target.is_relative_to(HTML_DIR):
        raise HTTPException(status_code=400, detail="Invalid graphic path")
    return target


def _image_src(src: str) -> str:
    """Check an image path and return it as the page should write it."""
    if Path(src).suffix.lower() not in IMAGE_SUFFIXES:
        raise HTTPException(
            status_code=422, detail="src must be an svg, png, jpg, gif or webp file"
        )
    try:
        file = _safe(
            GRAPHICS_DIR, src
        )  # blocks "..", absolute paths and symlink escapes
    except HTTPException:
        raise HTTPException(
            status_code=422, detail=f"No such image in the graphics folder: {src}"
        )
    return file.relative_to(GRAPHICS_DIR).as_posix()


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _write_new(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)  # building-a/floor-2/ ...
    with open(path, "x", encoding="utf-8") as f:  # "x": fail if it already exists
        f.write(text)


def _replace(path: Path, text: str) -> None:
    """Write to a temp file, then swap it in, so a crash never leaves half a page."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


@router.post("", status_code=201, dependencies=EDITOR_ONLY)
async def create_graphic(data: GraphicCreate):
    last = data.path.rsplit("/", 1)[-1]  # "ahu1" for "building-a/floor-2/ahu1"
    title = data.title or last.replace("-", " ").replace("_", " ").title()
    target = _graphic_target(data.path)
    page = editor.new_page(title, base_href=GRAPHICS_URL)
    try:
        await asyncio.to_thread(_write_new, target, page)
    except FileExistsError:
        raise HTTPException(
            status_code=409, detail=f"Graphic {data.path!r} already exists"
        )
    except NotADirectoryError:
        # a folder in the path is already a file, or the reverse
        raise HTTPException(
            status_code=409, detail=f"{data.path!r} conflicts with an existing file"
        )
    return {"path": data.path, "url": f"/graphics/{data.path}"}


@router.post("/{graphic:path}/points", status_code=201, dependencies=EDITOR_ONLY)
async def add_point_to_graphic(
    graphic: str, data: PointPlacement, db: AsyncSession = Depends(get_db)
):
    path = _graphic_file(graphic)

    rows = await get_points_by_point_ids(db, [data.point_id])
    if not rows:
        raise HTTPException(
            status_code=404, detail=f"Point {data.point_id} does not exist"
        )
    point = rows[0]

    label = (
        data.label if data.label is not None else _text(getattr(point, "name", None))
    )
    units = (
        data.units if data.units is not None else _text(getattr(point, "units", None))
    )
    tag = editor.point_tag(data.point_id, data.x, data.y, label, units, data.decimals)

    async with _edit_lock:
        page = await asyncio.to_thread(path.read_text, "utf-8")
        if data.point_id in editor.existing_point_ids(page):
            raise HTTPException(
                status_code=409,
                detail=f"Point {data.point_id} is already on {graphic!r}",
            )
        await asyncio.to_thread(_replace, path, editor.add_point(page, tag))

    return {"path": graphic, "url": f"/graphics/{graphic}", "added": tag}


@router.post("/{graphic:path}/images", status_code=201, dependencies=EDITOR_ONLY)
async def add_image_to_graphic(graphic: str, data: ImagePlacement):
    path = _graphic_file(graphic)
    src = _image_src(data.src)
    alt = data.alt if data.alt is not None else Path(src).stem
    tag = editor.image_tag(src, data.x, data.y, alt, data.width, data.height)

    async with _edit_lock:
        page = await asyncio.to_thread(path.read_text, "utf-8")
        await asyncio.to_thread(_replace, path, editor.add_image(page, tag))

    return {"path": graphic, "url": f"/graphics/{graphic}", "added": tag}
