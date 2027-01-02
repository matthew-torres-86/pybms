"""
Serves the graphics folder, and edits it.

  GET  /graphics                      the Graphics page (app/frontend), listing every graphic
  GET  /graphics/_api/graphics        the same list as JSON: [{path, url}]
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

The drag-and-drop editor:

  GET    /graphics/_edit/{path}                 the page plus the editor
  GET    /graphics/_api/points?q=               points for the palette
  GET    /graphics/_api/images?q=               image files for the palette
  PATCH  /graphics/{path}/elements/{n}          move element n          (x, y, version)
  PATCH  /graphics/{path}/elements/{n}/properties   edit element n: label, size, image ... (version)
  DELETE /graphics/{path}/elements/{n}?version= remove element n
  POST   /graphics/{path}/boundimages           add a bound image

The routes that change a graphic, and the editor page, rewrite files that run in
every operator's browser, so they ALWAYS require an editing role (see
ROLES_THAT_CAN_EDIT_GRAPHICS and EDITOR_ONLY), whatever you decide for the read routes.
"""

import asyncio
import html
import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# REQUIRED by the write routes below. Adjust the import path to wherever your
# other routes get it. If the path is wrong the app fails to start, which is
# the safe way to fail.
from app.auth import get_current_user
from app.db.crud.points import get_points_by_point_ids  # your get_points_by_point_ids
from app.db.engine import get_db  # adjust likewise
from app.db.models.point import Point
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

# Who may change graphics. Editing rewrites files that run in every operator's
# browser, so it takes more than a login. Adjust to the roles your User model uses.
ROLES_THAT_CAN_EDIT_GRAPHICS = {"admin"}


def can_edit_graphics(user) -> bool:
    role = getattr(user, "role", None)
    role = getattr(role, "value", role)  # works for plain strings and Enum roles
    return str(role).lower() in ROLES_THAT_CAN_EDIT_GRAPHICS  # no role at all -> False


def _actor(user) -> str:
    for attribute in ("username", "email", "name", "id"):
        value = getattr(user, attribute, None)
        if value:
            return str(value)
    return "unknown"


async def require_graphics_editor(user=Depends(get_current_user)):
    if not can_edit_graphics(user):
        raise HTTPException(status_code=403, detail="Your role cannot edit graphics")
    return user


# The editor page and every route that changes a graphic need this, even if the
# read routes above do not require a login at all.
EDITOR_ONLY = [Depends(require_graphics_editor)]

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


def graphic_index() -> list[dict]:
    """Every graphic with its title and how many points it shows: [{path, title, points}].
    Read by the app's Graphics page (app/frontend)."""
    index = []
    for path in _graphic_paths():
        try:
            page = (HTML_DIR / f"{path}.html").read_text(encoding="utf-8")
        except OSError:  # removed since the listing was made
            continue
        title = layout.page_title(page)
        index.append(
            {
                "path": path,
                "title": (
                    path.rsplit("/", 1)[-1] if title == "Graphic" else title
                ),  # "Graphic" is what a page with no title gets
                "points": len(editor.existing_point_ids(page)),
            }
        )
    return index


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


def _list_images(query: str, limit: int) -> list[str]:
    """Image files under the graphics folder whose path contains `query`, for the editor's palette.
    Skips html/ (pages, css, js) and any folder starting with "_" or "."."""
    needle = query.strip().lower()
    found: list[str] = []
    for folder, subfolders, files in os.walk(GRAPHICS_DIR):
        at_top = Path(folder) == GRAPHICS_DIR
        subfolders[:] = sorted(
            d
            for d in subfolders
            if not d.startswith((".", "_")) and not (at_top and d == "html")
        )
        for name in sorted(files):
            if Path(name).suffix.lower() not in IMAGE_SUFFIXES:
                continue
            relative = (Path(folder) / name).relative_to(GRAPHICS_DIR).as_posix()
            if needle in relative.lower():
                found.append(relative)
                if len(found) >= limit:
                    return found
    return found


async def _list_points(db: AsyncSession, query: str, limit: int) -> list[dict]:
    """Points for the editor's palette: by number, or by part of the name."""
    statement = select(Point).order_by(Point.id).limit(limit)
    query = query.strip()
    name_column = getattr(Point, "name", None)
    if query.isdigit():
        statement = statement.where(Point.id == int(query))
    elif query and name_column is not None:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        statement = statement.where(name_column.ilike(f"%{escaped}%", escape="\\"))
    rows = (await db.scalars(statement)).all()
    return [
        {
            "id": p.id,
            "name": _text(getattr(p, "name", None)),
            "units": _text(getattr(p, "units", None)),
        }
        for p in rows
    ]


# ---- the editor: its page and its lookups ---------------------------------------
# These MUST stay above the catch-all below, or the catch-all would answer for
# them. Their names start with "_", which no graphic can have.


@router.get("/_edit/{graphic:path}")
async def edit_graphic(
    graphic: str,
    user=Depends(require_graphics_editor),
    db: AsyncSession = Depends(get_db),
):
    """The page as people see it, plus the editor: every movable element is
    numbered (data-eid), and the file's current version is embedded so a later
    edit can be refused if someone else changed the file in between."""
    path = _graphic_file(graphic)
    raw = path.read_text(encoding="utf-8")
    page = editor.prepare_for_editing(
        editor.stamp_elements(raw),
        graphic=graphic,
        version=editor.page_version(raw),
        base=GRAPHICS_URL,
    )
    rows = await get_points_by_point_ids(db, sorted(_point_ids(page)))
    points = {p.id: p for p in rows}
    return HTMLResponse(
        layout.apply_layout(render_points(page, points), _header_for(graphic, page)),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/_api/points")
async def palette_points(
    q: str = Query("", max_length=80),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(require_graphics_editor),
    db: AsyncSession = Depends(get_db),
):
    return await _list_points(db, q, limit)


@router.get("/_api/images")
async def palette_images(
    q: str = Query("", max_length=120),
    limit: int = Query(60, ge=1, le=200),
    user=Depends(require_graphics_editor),
):
    return await asyncio.to_thread(_list_images, q, limit)


# GET /graphics itself is the app's Graphics page (app/frontend). This is the same list for programs.
@router.get("/_api/graphics")
async def list_graphics() -> list[dict[str, str]]:
    return [{"path": p, "url": f"/graphics/{p}"} for p in _graphic_paths()]


@router.get("/{path:path}")
async def serve_graphics(path: str, db: AsyncSession = Depends(get_db)):
    if path == "":  # /graphics/ is the list of graphics
        return RedirectResponse(url="/graphics", status_code=307)

    if Path(path).suffix.lower() in ("", ".html"):
        name = path.removesuffix(".html")
        if layout.is_partial(name):  # _header.html and friends are furniture, not pages
            raise HTTPException(status_code=404, detail="Not found")
        page = _safe(HTML_DIR, f"{name}.html").read_text(encoding="utf-8")

        rows = await get_points_by_point_ids(db, sorted(_point_ids(page)))
        points = {p.id: p for p in rows}
        return HTMLResponse(
            # values first, then the shared header around the finished page
            # (a <base> first, so images/... means "from the graphics folder" for a page in a subfolder too,
            # exactly as it does in the editor)
            layout.apply_layout(
                editor.with_base(render_points(page, points), GRAPHICS_URL),
                _header_for(name, page),
            ),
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
    """Check an image path and return it as the page should write it. An svg's address may end in
    #svgView(preserveAspectRatio(none)) (see editor.split_svg_view): the file is checked without it, and the
    ending is kept."""
    try:
        path, ending = editor.split_svg_view(src)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if Path(path).suffix.lower() not in IMAGE_SUFFIXES:
        raise HTTPException(
            status_code=422, detail="src must be an svg, png, jpg, gif or webp file"
        )
    try:
        file = _safe(
            GRAPHICS_DIR, path
        )  # blocks "..", absolute paths and symlink escapes
    except HTTPException:
        raise HTTPException(
            status_code=422, detail=f"No such image in the graphics folder: {path}"
        )
    return file.relative_to(GRAPHICS_DIR).as_posix() + ending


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


# =============================================================================
# Editing from the drag-and-drop editor: move, delete, add a bound image
#
# Move and delete carry the file version the page was loaded with. If the file
# has changed since (another editor, a hand edit), they are refused with 409
# rather than applied to whatever now has that number.
# =============================================================================


class MoveElement(BaseModel):
    version: str = Field(min_length=1, max_length=64)
    x: int = Field(ge=0, le=20000)
    y: int = Field(ge=0, le=20000)


class BoundImageRow(BaseModel):
    src: str = Field(max_length=300, pattern=NO_CONTROL_CHARS)
    value_range: str | None = Field(None, max_length=40)

    @field_validator("value_range")
    @classmethod
    def _valid_range(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return editor.check_value_range(value)  # a ValueError becomes a 422


class BoundImagePlacement(BaseModel):
    point_id: int = Field(ge=1)
    x: int = Field(ge=0, le=20000)
    y: int = Field(ge=0, le=20000)
    width: int | None = Field(None, ge=1, le=20000)
    height: int | None = Field(None, ge=1, le=20000)
    alt: str | None = Field(None, max_length=100, pattern=NO_CONTROL_CHARS)
    images: list[BoundImageRow] = Field(min_length=1, max_length=20)


def _check_version(page: str, version: str) -> None:
    if editor.page_version(page) != version:
        raise HTTPException(
            status_code=409,
            detail="This graphic was changed by someone else. Reload the page to continue.",
        )


@router.patch("/{graphic:path}/elements/{eid}")
async def move_element(
    graphic: str, eid: int, data: MoveElement, user=Depends(require_graphics_editor)
):
    path = _graphic_file(graphic)
    async with _edit_lock:
        page = await asyncio.to_thread(path.read_text, "utf-8")
        _check_version(page, data.version)
        try:
            updated = editor.set_position(page, eid, data.x, data.y)
        except IndexError:
            raise HTTPException(
                status_code=404,
                detail="That element no longer exists. Reload the page.",
            )
        await asyncio.to_thread(_replace, path, updated)
    logger.warning(
        "GRAPHIC EDIT by=%s graphic=%s move element=%s to x=%s y=%s",
        _actor(user),
        graphic,
        eid,
        data.x,
        data.y,
    )
    return {"version": editor.page_version(updated)}


@router.delete("/{graphic:path}/elements/{eid}")
async def delete_element(
    graphic: str,
    eid: int,
    version: str = Query(..., min_length=1, max_length=64),
    user=Depends(require_graphics_editor),
):
    path = _graphic_file(graphic)
    async with _edit_lock:
        page = await asyncio.to_thread(path.read_text, "utf-8")
        _check_version(page, version)
        try:
            updated = editor.remove_element(page, eid)
        except IndexError:
            raise HTTPException(
                status_code=404,
                detail="That element no longer exists. Reload the page.",
            )
        await asyncio.to_thread(_replace, path, updated)
    logger.warning(
        "GRAPHIC EDIT by=%s graphic=%s delete element=%s", _actor(user), graphic, eid
    )
    return {"version": editor.page_version(updated)}


@router.post("/{graphic:path}/boundimages", status_code=201)
async def add_bound_image_to_graphic(
    graphic: str,
    data: BoundImagePlacement,
    user=Depends(require_graphics_editor),
    db: AsyncSession = Depends(get_db),
):
    path = _graphic_file(graphic)

    rows = await get_points_by_point_ids(db, [data.point_id])
    if not rows:
        raise HTTPException(
            status_code=404, detail=f"Point {data.point_id} does not exist"
        )
    images = [(_image_src(row.src), row.value_range) for row in data.images]
    alt = (
        data.alt
        if data.alt is not None
        else (_text(getattr(rows[0], "name", None)) or "")
    )

    block = editor.boundimg_block(
        data.point_id,
        data.x,
        data.y,
        images,
        alt=alt,
        width=data.width,
        height=data.height,
    )
    async with _edit_lock:
        page = await asyncio.to_thread(path.read_text, "utf-8")
        await asyncio.to_thread(_replace, path, editor.add_image(page, block))
    logger.warning(
        "GRAPHIC EDIT by=%s graphic=%s add boundimg point=%s",
        _actor(user),
        graphic,
        data.point_id,
    )
    return {"path": graphic, "url": f"/graphics/{graphic}", "added": block}


class ElementProperties(BaseModel):
    """What double-click-to-edit and drag-to-resize send. Only the fields that are
    SENT are changed; a field sent as null (or blank text) is removed from the
    element. Which fields suit which kind of element is checked in edit_element."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1, max_length=64)
    point_id: int | None = Field(None, ge=1)
    label: str | None = Field(None, max_length=64, pattern=NO_CONTROL_CHARS)
    units: str | None = Field(None, max_length=16, pattern=NO_CONTROL_CHARS)
    decimals: int | None = Field(None, ge=0, le=6)
    src: str | None = Field(None, max_length=300, pattern=NO_CONTROL_CHARS)
    alt: str | None = Field(None, max_length=100, pattern=NO_CONTROL_CHARS)
    width: int | None = Field(None, ge=1, le=20000)
    height: int | None = Field(None, ge=1, le=20000)
    images: list[BoundImageRow] | None = Field(None, min_length=1, max_length=20)


@router.patch("/{graphic:path}/elements/{eid}/properties")
async def edit_element(
    graphic: str,
    eid: int,
    data: ElementProperties,
    user=Depends(require_graphics_editor),
    db: AsyncSession = Depends(get_db),
):
    path = _graphic_file(graphic)
    sent = data.model_fields_set - {"version"}  # the fields the editor actually sent
    if not sent:
        raise HTTPException(status_code=422, detail="Nothing to change")

    # Everything that needs the database or the image folder is checked BEFORE the
    # file is locked, so a slow lookup never holds up other editors.
    if "point_id" in sent:
        if data.point_id is None:
            raise HTTPException(status_code=422, detail="The point cannot be empty")
        if not await get_points_by_point_ids(db, [data.point_id]):
            raise HTTPException(
                status_code=404, detail=f"Point {data.point_id} does not exist"
            )
    fields = {name: getattr(data, name) for name in sent if name != "images"}
    if fields.get("src") is not None:
        fields["src"] = _image_src(
            fields["src"]
        )  # must be a real image file in the graphics folder
    images = None
    if "images" in sent:
        if data.images is None:
            raise HTTPException(status_code=422, detail="Give at least one image")
        images = [(_image_src(row.src), row.value_range) for row in data.images]

    async with _edit_lock:
        page = await asyncio.to_thread(path.read_text, "utf-8")
        _check_version(page, data.version)
        try:
            element = editor.element_at(page, eid)
        except IndexError:
            raise HTTPException(
                status_code=404,
                detail="That element no longer exists. Reload the page.",
            )
        if images is not None and element.kind != "boundimg":
            raise HTTPException(
                status_code=422, detail="Only a bound image has a list of images"
            )
        try:
            changes = editor.attribute_changes(element.kind, fields)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        if (
            element.kind == "point" and "id" in changes
        ):  # re-pointing a <point>: not onto one already there
            current = editor.attribute_values(page, eid).get("id")
            if changes["id"] != current and data.point_id in editor.existing_point_ids(
                page
            ):
                raise HTTPException(
                    status_code=409,
                    detail=f"Point {data.point_id} is already on {graphic!r}",
                )

        updated = editor.set_attributes(page, eid, changes) if changes else page
        if images is not None:
            updated = editor.set_boundimg_images(updated, eid, images)
        await asyncio.to_thread(_replace, path, updated)
    logger.warning(
        "GRAPHIC EDIT by=%s graphic=%s edit element=%s fields=%s",
        _actor(user),
        graphic,
        eid,
        sorted(sent),
    )
    return {"version": editor.page_version(updated)}
