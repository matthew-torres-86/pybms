"""
Text-level editing of graphic pages (graphics/html/*.html).

The pages stay plain, hand-editable HTML. This module only builds the tags and
inserts them in a sensible place, matching the indentation of what is already
there, so a page edited through the API still looks hand-written and diffs
cleanly in git.

Stdlib only: no web framework, no database. Everything that goes into a page
is HTML-escaped, because these pages are served to operators' browsers.

Where new elements go:
  point  after the last <point>, else after the "Live points" comment,
         else before the first <img>, else before </body>
  image  after the last <img>, else after the "Equipment" comment,
         else before </body>
Later elements are drawn on top of earlier ones, so a new image lands on top.

Anything inside an HTML comment is ignored when looking for anchors, so a
commented-out <point> is never used as an insertion point.
"""

from __future__ import annotations

import html
import re

# One folder or graphic name. No dots, so ".." and file extensions are impossible.
NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"

# A graphic is identified by a path such as "building-a/floor-2/ahu1", which is
# stored as graphics/html/building-a/floor-2/ahu1.html and served at
# /graphics/building-a/floor-2/ahu1
MAX_DEPTH = 6
MAX_PATH_LENGTH = 200
# These folders hold the css/js/svg that pages link to, so a graphic may not start with them
RESERVED_FIRST_SEGMENTS = {"js", "css", "svg"}

_SEGMENT = re.compile(NAME_PATTERN)


def normalize_graphic_path(path: str) -> str:
    """
    Return `path` if it is a valid graphic path, otherwise raise ValueError
    with a readable reason. Valid: one to MAX_DEPTH names joined by "/", each
    made of letters, digits, "-" and "_".
    """
    if not path or len(path) > MAX_PATH_LENGTH:
        raise ValueError(f"Path must be 1 to {MAX_PATH_LENGTH} characters")
    segments = path.split("/")
    if len(segments) > MAX_DEPTH:
        raise ValueError(f"Path can be at most {MAX_DEPTH} levels deep")
    for segment in segments:
        if not _SEGMENT.fullmatch(segment):
            raise ValueError(
                f"Invalid name {segment!r}: use 1 to 64 letters, digits, '-' or '_', "
                "starting with a letter or digit, with single '/' between levels"
            )
    if segments[0].lower() in RESERVED_FIRST_SEGMENTS:
        raise ValueError(
            f"The first folder cannot be named {segments[0]!r}; it is reserved"
        )
    return path


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
{base}    <script src="js/graphic.js"></script>
    <link rel="stylesheet" href="css/graphic.css">
    <title>{title}</title>
</head>
<body>
    <h1>{title}</h1>

    <!-- Live points. id = the point ID in your database.
         Optional: label, units, decimals. -->

    <!-- Equipment (x and y are pixels from the top-left of the page) -->

</body>
</html>
"""

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_POINT = re.compile(r"<point\b[^>]*>.*?</point>", re.I | re.S)
_IMG = re.compile(r"<img\b[^>]*>", re.I)
_ID_ATTR = re.compile(r"""(?<![\w-])id\s*=\s*["']([^"']+)["']""", re.I)


# ---- building tags ---------------------------------------------------------------


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def new_page(title: str, base_href: str | None = None) -> str:
    """
    A new, empty page. With `base_href` (e.g. "/graphics/") every relative link
    in it (js/, css/, svg/...) resolves from that folder, so the page works at
    any depth: /graphics/ahu1 and /graphics/building-a/floor-2/ahu1 alike.
    """
    base = f'    <base href="{_attr(base_href)}">\n' if base_href else ""
    return PAGE_TEMPLATE.format(title=html.escape(title), base=base)


def point_tag(
    point_id: int,
    x: int,
    y: int,
    label: str | None = None,
    units: str | None = None,
    decimals: int | None = None,
) -> str:
    parts = [f'id="{int(point_id)}"']
    if label:
        parts.append(f'label="{_attr(label)}"')
    if units:
        parts.append(f'units="{_attr(units)}"')
    if decimals is not None:
        parts.append(f'decimals="{int(decimals)}"')
    parts += ['position="absolute"', f'x="{int(x)}"', f'y="{int(y)}"']
    return f"<point {' '.join(parts)}></point>"


def image_tag(
    src: str,
    x: int,
    y: int,
    alt: str = "",
    width: int | None = None,
    height: int | None = None,
) -> str:
    parts = [f'src="{_attr(src)}"', f'alt="{_attr(alt)}"']
    parts += ['position="absolute"', f'x="{int(x)}"', f'y="{int(y)}"']
    if width is not None:
        parts.append(f'width="{int(width)}"')
    if height is not None:
        parts.append(f'height="{int(height)}"')
    return f"<img {' '.join(parts)}/>"


# ---- reading a page -----------------------------------------------------------------


def _mask_comments(page: str) -> str:
    """Blank out comment text but keep every position the same."""
    return _COMMENT.sub(lambda m: " " * len(m.group()), page)


def existing_point_ids(page: str) -> set[int]:
    ids: set[int] = set()
    for tag in _POINT.finditer(_mask_comments(page)):
        match = _ID_ATTR.search(tag.group())
        if match and match[1].isdigit():
            ids.add(int(match[1]))
    return ids


# ---- inserting ------------------------------------------------------------------------


def _indent_of(page: str, pos: int) -> str:
    line_start = page.rfind("\n", 0, pos) + 1
    match = re.match(r"[ \t]*", page[line_start:])
    if match:
        return match.group()
    return ""


def _insert_after(page: str, start: int, end: int, tag: str) -> str:
    """New line right after [start:end], indented like the line `start` is on."""
    return page[:end] + "\n" + _indent_of(page, start) + tag + page[end:]


def _insert_before_line(page: str, pos: int, tag: str) -> str:
    line_start = page.rfind("\n", 0, pos) + 1
    return page[:line_start] + _indent_of(page, pos) + tag + "\n" + page[line_start:]


def _insert_before_body_end(page: str, tag: str) -> str:
    pos = page.lower().rfind("</body>")
    if pos == -1:
        return page.rstrip("\n") + "\n    " + tag + "\n"
    line_start = page.rfind("\n", 0, pos) + 1
    if page[line_start:pos].strip() == "":
        return page[:line_start] + "    " + tag + "\n" + page[line_start:]
    return page[:pos] + tag + "\n" + page[pos:]


def _last_match(pattern: re.Pattern, text: str) -> re.Match | None:
    last = None
    for last in pattern.finditer(text):
        pass
    return last


def _comment_containing(page: str, keyword: str) -> re.Match | None:
    for comment in _COMMENT.finditer(page):
        if keyword in comment.group().lower():
            return comment
    return None


def add_point(page: str, tag: str) -> str:
    last = _last_match(_POINT, _mask_comments(page))
    if last:
        return _insert_after(page, last.start(), last.end(), tag)

    note = _comment_containing(page, "live points")
    if note:
        return _insert_after(page, note.start(), note.end(), tag)

    first_image = _IMG.search(_mask_comments(page))
    if first_image:
        return _insert_before_line(page, first_image.start(), tag)

    return _insert_before_body_end(page, tag)


def add_image(page: str, tag: str) -> str:
    last = _last_match(_IMG, _mask_comments(page))
    if last:
        return _insert_after(page, last.start(), last.end(), tag)

    note = _comment_containing(page, "equipment")
    if note:
        return _insert_after(page, note.start(), note.end(), tag)

    return _insert_before_body_end(page, tag)
