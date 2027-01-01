"""
Shared page furniture for graphics: one header for every page.

The header lives in ONE file, graphics/html/_header.html, and is added to each
page when the page is SERVED. The page files on disk are never touched, so
they stay plain, hand-editable HTML (and the page editor keeps working).

What apply_layout does to a served page:

    <body ...>
    <header>...your _header.html...</header>
    <div class="graphic-canvas"> ...the page's own content... </div>
    </body>

The canvas matters: pages position things with pixel x and y "from the top-left
of the page". Wrapping the content in a positioned canvas below the header keeps
those numbers meaning exactly what they did, without anything sitting under the header.

A page opts out with   <body data-header="off">   (kiosk or embedded views).
A name or folder starting with an underscore is a partial, not a graphic.

Standard library only.
"""

from __future__ import annotations

import html
import re
from urllib.parse import quote

HEADER_FILE = "_header.html"

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_BODY_OPEN = re.compile(r"<body\b[^>]*>", re.I)
_BODY_CLOSE = re.compile(r"</body\s*>", re.I)
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title\s*>", re.I | re.S)
_HEADER_OFF = re.compile(r"""\bdata-header\s*=\s*["']?off\b""", re.I)
_SLOT = re.compile(r"\{\{(title|nav)\}\}")


def _masked(page: str) -> str:
    """Blank out comment text but keep every position the same."""
    return _COMMENT.sub(lambda m: " " * len(m.group()), page)


def is_partial(path: str) -> bool:
    """True for _header.html, or anything inside a folder starting with an underscore."""
    return any(part.startswith("_") for part in path.split("/"))


def page_title(page: str) -> str:
    match = _TITLE.search(_masked(page))
    return (html.unescape(match[1]).strip() if match else "") or "Graphic"


def nav_html(paths: list[str], current: str | None, base: str = "/graphics/") -> str:
    """A drop-down list of every graphic. `paths` look like "building-a/floor-2/ahu1"."""
    if not paths:
        return ""
    items = []
    for path in paths:
        here = ' aria-current="page"' if path == current else ""
        href = html.escape(base + quote(path))
        label = html.escape(path.replace("/", " / "))
        items.append(f'<li><a href="{href}"{here}>{label}</a></li>')
    return (
        '<nav class="graphic-nav"><details><summary>Open a graphic</summary><ul>'
        + "".join(items)
        + "</ul></details></nav>"
    )


def fill_header(template: str, *, title: str, nav: str) -> str:
    """Fill {{title}} (escaped) and {{nav}} in the header file. One pass, so text
    that ends up in the title is never treated as a slot itself.

    Comments in the header file are dropped first: they are notes for whoever
    edits the file, so they are never sent to browsers, and a slot named in one
    is not expanded."""
    slots = {"title": html.escape(title), "nav": nav}
    return _SLOT.sub(lambda match: slots[match[1]], _COMMENT.sub("", template))


def apply_layout(page: str, header: str | None) -> str:
    """Put `header` above the page's content and wrap the content in the canvas.
    A page that is not recognisably a page, or has opted out, is returned unchanged."""
    if not header or not header.strip():
        return page

    masked = _masked(page)
    opening = _BODY_OPEN.search(masked)
    if opening is None or _HEADER_OFF.search(opening.group()):
        return page
    if 'class="graphic-canvas"' in masked:  # already done: never add a second header
        return page

    closing = None
    for closing in _BODY_CLOSE.finditer(masked):
        pass
    if closing is None or closing.start() < opening.end():
        return page

    return (
        page[: opening.end()]
        + "\n"
        + header.strip()
        + '\n<div class="graphic-canvas">'
        + page[opening.end() : closing.start()]
        + "</div>\n"
        + page[closing.start() :]
    )
