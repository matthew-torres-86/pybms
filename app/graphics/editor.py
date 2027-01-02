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

For the drag-and-drop editor it can also number the positioned elements of a
page (list_elements), move or remove one by that number (set_position,
remove_element), and fingerprint a page (page_version) so an edit made against
an out-of-date copy can be refused instead of changing the wrong element.
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass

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
_BOUNDIMG = re.compile(r"<boundimg\b[^>]*>.*?</boundimg>", re.I | re.S)
_BODY_OPEN = re.compile(r"<body\b[^>]*>", re.I)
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


# An SVG can be fitted to its box WITHOUT keeping its proportions (so a pipe can be made longer without also
# getting thicker) by ending its address with #svgView(preserveAspectRatio(none)). The browser reads that, and
# the file on disk is untouched. This is the only kind of "#..." ending an image address may have.
SVG_VIEW = re.compile(r"#svgView\([A-Za-z0-9(), ]{1,80}\)")


def split_svg_view(src: str) -> tuple[str, str]:
    """An image address as (the path to the file, the #svgView(...) ending or ""). Anything else is left
    exactly as it was: an address with no such ending, or a file name that simply contains a "#".
    ValueError, in plain words, if the ending is there but the file is not an svg."""
    found = SVG_VIEW.search(src)
    if found is None or found.end() != len(src):
        return src, ""
    path = src[: found.start()]
    if not path.lower().endswith(".svg"):
        raise ValueError("A #svgView(...) ending only works on an svg file.")
    return path, found.group(0)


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
    return match.group() if match else ""


def _insert_after(page: str, start: int, end: int, tag: str) -> str:
    """New line right after [start:end], indented like the line `start` is on."""
    indent = _indent_of(page, start)
    return page[:end] + "\n" + indent + tag.replace("\n", "\n" + indent) + page[end:]


def _insert_before_line(page: str, pos: int, tag: str) -> str:
    line_start = page.rfind("\n", 0, pos) + 1
    indent = _indent_of(page, pos)
    return (
        page[:line_start]
        + indent
        + tag.replace("\n", "\n" + indent)
        + "\n"
        + page[line_start:]
    )


def _insert_before_body_end(page: str, tag: str) -> str:
    pos = page.lower().rfind("</body>")
    if pos == -1:
        return page.rstrip("\n") + "\n    " + tag.replace("\n", "\n    ") + "\n"
    line_start = page.rfind("\n", 0, pos) + 1
    if page[line_start:pos].strip() == "":
        return (
            page[:line_start]
            + "    "
            + tag.replace("\n", "\n    ")
            + "\n"
            + page[line_start:]
        )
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


def _pictures(page: str) -> list[tuple[int, int]]:
    """
    (start, end) of every picture on the page, in order: each plain <img>, and
    each <boundimg>...</boundimg> as ONE unit. The <img> tags inside a
    <boundimg> are its states, not separate pictures, so inserting next to one
    would add a state to the wrong picture.
    """
    masked = _mask_comments(page)
    bound = [(m.start(), m.end()) for m in _BOUNDIMG.finditer(masked)]
    loose = [
        (m.start(), m.end())
        for m in _IMG.finditer(masked)
        if not any(start <= m.start() < end for start, end in bound)
    ]
    return sorted(bound + loose)


def add_point(page: str, tag: str) -> str:
    last = _last_match(_POINT, _mask_comments(page))
    if last:
        return _insert_after(page, last.start(), last.end(), tag)

    note = _comment_containing(page, "live points")
    if note:
        return _insert_after(page, note.start(), note.end(), tag)

    pictures = _pictures(page)
    if pictures:
        return _insert_before_line(page, pictures[0][0], tag)

    return _insert_before_body_end(page, tag)


def add_image(page: str, tag: str) -> str:
    pictures = _pictures(page)
    if pictures:
        start, end = pictures[-1]
        return _insert_after(page, start, end, tag)

    note = _comment_containing(page, "equipment")
    if note:
        return _insert_after(page, note.start(), note.end(), tag)

    return _insert_before_body_end(page, tag)


# ---- building a bound image ----------------------------------------------------

_NUMBER = r"-?\d+(?:\.\d+)?"
_RANGE = re.compile(rf"({_NUMBER})?(?::({_NUMBER})?)?")


def check_value_range(text: str) -> str:
    """A value-range for a <boundimg> child: "20:40", ":20" (up to 20), "80:" (80 and
    over) or "5" (exactly 5). Returns it trimmed, or raises ValueError."""
    text = text.strip()
    match = _RANGE.fullmatch(text)
    if not text or match is None or (match[1] is None and match[2] is None):
        raise ValueError(
            f"Not a value range: {text!r}. Use forms like 20:40, :20, 80: or 5"
        )
    if (
        match[1] is not None
        and match[2] is not None
        and float(match[1]) > float(match[2])
    ):
        raise ValueError(
            f"Range {text!r} runs backwards: the low end is above the high end"
        )
    return text


def boundimg_block(
    point_id: int,
    x: int,
    y: int,
    images: list[tuple[str, str | None]],
    alt: str = "",
    width: int | None = None,
    height: int | None = None,
) -> str:
    """A whole <boundimg> as several lines. `images` is [(src, value_range or None), ...]
    in the order they should appear."""
    parts = [f'point-id="{int(point_id)}"']
    if alt:
        parts.append(f'alt="{_attr(alt)}"')
    parts += ['position="absolute"', f'x="{int(x)}"', f'y="{int(y)}"']
    if width is not None:
        parts.append(f'width="{int(width)}"')
    if height is not None:
        parts.append(f'height="{int(height)}"')
    lines = [f"<boundimg {' '.join(parts)}>"]
    for src, value_range in images:
        ranged = f'value-range="{_attr(value_range)}" ' if value_range else ""
        lines.append(f'    <img {ranged}src="{_attr(src)}" />')
    lines.append("</boundimg>")
    return "\n".join(lines)


# ---- finding, moving and removing elements -----------------------------------------

_OPEN_TAG = re.compile(r"<(?:point|boundimg|img)\b[^>]*>", re.I)
_ATTRIBUTE = re.compile(
    r"""\s+([^\s"'<>/=]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'<>=`]+))?"""
)


@dataclass(frozen=True)
class Element:
    index: int  # its number on the page: the editor's element id
    kind: str  # "point" | "boundimg" | "img"
    start: int  # the whole element, including children and closing tag
    end: int
    open_end: int  # where its opening tag ends


@dataclass(frozen=True)
class _Attribute:
    start: int  # the whole attribute, including the space before it
    end: int
    value_start: int | None  # the value with its quotes; None for a bare attribute
    value_end: int | None


def _attributes(open_tag: str) -> dict[str, _Attribute]:
    """Where each attribute sits inside an opening tag (the first one, if repeated).
    Scans one attribute at a time, so text inside a quoted value (label="a x=5") is
    never mistaken for one."""
    tag_name = re.match(r"<[A-Za-z][\w-]*", open_tag)
    position = tag_name.end() if tag_name else 0
    found: dict[str, _Attribute] = {}
    while True:
        match = _ATTRIBUTE.match(open_tag, position)
        if match is None:
            return found
        name = match[1].lower()
        if name not in found:
            has_value = match[2] is not None
            found[name] = _Attribute(
                match.start(),
                match.end(),
                match.start(2) if has_value else None,
                match.end(2) if has_value else None,
            )
        position = match.end()


def _value_spans(open_tag: str) -> dict[str, tuple[int, int | None]]:
    """Where each attribute that HAS a value keeps it."""
    return {
        name: (a.value_start, a.value_end)
        for name, a in _attributes(open_tag).items()
        if a.value_start is not None
    }


def list_elements(page: str) -> list[Element]:
    """Every element the editor can move, in page order: each <point>, each
    <boundimg> (as one), and each <img> that is not inside a <boundimg>, provided
    it has both x and y. Numbered from 0."""
    masked = _mask_comments(page)
    bound = [(m.start(), m.end()) for m in _BOUNDIMG.finditer(masked)]
    found = [("point", m.start(), m.end()) for m in _POINT.finditer(masked)]
    found += [("boundimg", start, end) for start, end in bound]
    found += [
        ("img", m.start(), m.end())
        for m in _IMG.finditer(masked)
        if not any(start <= m.start() < end for start, end in bound)
    ]

    elements: list[Element] = []
    for kind, start, end in sorted(found, key=lambda item: item[1]):
        opening = _OPEN_TAG.match(masked, start)
        if opening is None:
            continue
        spans = _value_spans(page[start : opening.end()])
        if "x" in spans and "y" in spans:
            elements.append(Element(len(elements), kind, start, end, opening.end()))
    return elements


def _element(page: str, index: int) -> Element:
    elements = list_elements(page)
    if not isinstance(index, int) or not 0 <= index < len(elements):
        raise IndexError(f"No element {index} (this page has {len(elements)})")
    return elements[index]


def stamp_elements(page: str) -> str:
    """Add data-eid="N" to every movable element, for the edit page only. The file
    on disk is never stamped."""
    for element in reversed(list_elements(page)):
        at = element.start + 1 + len(element.kind)  # just after "<point"
        page = page[:at] + f' data-eid="{element.index}"' + page[at:]
    return page


def set_position(page: str, index: int, x: int, y: int) -> str:
    """Change x and y on element `index` and nothing else. IndexError if there is no such element."""
    element = _element(page, index)
    tag = page[element.start : element.open_end]
    spans = _value_spans(tag)
    for name, value in sorted(
        (("x", x), ("y", y)), key=lambda item: -spans[item[0]][0]
    ):
        begin, end = spans[name]
        tag = tag[:begin] + f'"{int(value)}"' + tag[end:]
    return page[: element.start] + tag + page[element.open_end :]


def remove_element(page: str, index: int) -> str:
    """Remove element `index`. If it sat on lines of its own, the lines go too, so no blank gaps build up."""
    element = _element(page, index)
    line_start = page.rfind("\n", 0, element.start) + 1
    line_end = page.find("\n", element.end)
    line_end = len(page) if line_end == -1 else line_end
    if (
        page[line_start : element.start].strip() == ""
        and page[element.end : line_end].strip() == ""
    ):
        return page[:line_start] + page[line_end + 1 :]
    return page[: element.start] + page[element.end :]


def page_version(page: str) -> str:
    """A fingerprint of the page text. An edit carries the version it was made against."""
    return hashlib.sha256(page.encode("utf-8")).hexdigest()[:16]


# ---- the edit page ----------------------------------------------------------------------


def with_base(page: str, base: str = "/graphics/") -> str:
    """Make every relative link in the page (images/..., css/..., js/...) mean "from the graphics folder",
    wherever the page itself is. The editor writes image paths that way, so a page in a subfolder
    (building-a/ahu1) must be read that way too, or its images are looked for in building-a/images/ and
    not found. A page that already has a <base> is left alone; so is one with no <head> to put it in.

    This is used both when a page is served and when it is opened for editing, so the two always agree.
    """
    masked = _mask_comments(page)
    head_open = re.search(r"<head\b[^>]*>", masked, re.I)
    head_close = re.search(r"</head\s*>", masked, re.I)
    if not (head_open and head_close) or re.search(r"<base\b", masked, re.I):
        return page
    return (
        page[: head_open.end()]
        + f'\n    <base href="{_attr(base)}">'
        + page[head_open.end() :]
    )


def prepare_for_editing(
    page: str, *, graphic: str, version: str, base: str = "/graphics/"
) -> str:
    """Turn a page into its edit-mode version: a <base> so links work from the edit
    URL, the graphic's name and version as <meta> tags, the editor's script and
    styles, and data-editing on <body> (which also switches off the click-a-point menu).
    """
    assets = (
        f'    <meta name="graphic-path" content="{_attr(graphic)}">\n'
        f'    <meta name="graphic-version" content="{_attr(version)}">\n'
        '    <link rel="stylesheet" href="css/editor.css">\n'
        '    <script src="js/editor.js" defer></script>\n'
    )

    head_close = re.search(r"</head\s*>", _mask_comments(page), re.I)
    if head_close:
        page = page[: head_close.start()] + assets + page[head_close.start() :]
    else:  # no <head>: the assets go at the end of the body instead
        page = _insert_before_body_end(page, assets.strip())
    page = with_base(page, base)

    body = _BODY_OPEN.search(_mask_comments(page))
    if body:
        page = page[: body.end() - 1] + " data-editing" + page[body.end() - 1 :]
    return page


# ---- changing an element's properties -------------------------------------------------------------

# The order attributes appear in on hand-written pages. A new attribute is slotted in
# by it, so the file still reads like the rest of the page.
_ATTRIBUTE_ORDER = {
    "point": ["id", "label", "units", "decimals", "position", "x", "y"],
    "img": ["src", "alt", "position", "x", "y", "width", "height"],
    "boundimg": ["point-id", "alt", "position", "x", "y", "width", "height"],
}

# editable field -> the attribute it lives in, for each kind of element
_EDITABLE = {
    "point": {
        "point_id": "id",
        "label": "label",
        "units": "units",
        "decimals": "decimals",
    },
    "img": {"src": "src", "alt": "alt", "width": "width", "height": "height"},
    "boundimg": {
        "point_id": "point-id",
        "alt": "alt",
        "width": "width",
        "height": "height",
    },
}
_REQUIRED = {"id", "src", "point-id"}  # an element is useless without these


def element_at(page: str, index: int) -> Element:
    """The element numbered `index`. IndexError if there is none."""
    return _element(page, index)


def attribute_values(page: str, index: int) -> dict[str, str]:
    """An element's own attributes, as text (unquoted and unescaped)."""
    element = _element(page, index)
    tag = page[element.start : element.open_end]
    values = {}
    for name, a in _attributes(tag).items():
        if a.value_start is not None:
            values[name] = html.unescape(tag[a.value_start : a.value_end].strip("\"'"))
    return values


def attribute_changes(kind: str, fields: dict[str, object]) -> dict[str, str | None]:
    """Turn the editor's fields (point_id, label, width, ...) into attribute changes
    for an element of this kind. A value of None removes the attribute. ValueError
    for a field this kind of element does not have, or for emptying one it needs."""
    editable = _EDITABLE.get(kind, {})
    changes: dict[str, str | None] = {}
    for field, value in fields.items():
        if field not in editable:
            raise ValueError(f"A {kind} has no {field.replace('_', ' ')}")
        name = editable[field]
        if isinstance(value, str):
            value = value.strip()
            if (
                value == "" and name != "alt"
            ):  # an empty description stays as alt="", which is meaningful
                value = None
        elif value is not None:
            value = str(value)
        if value is None and name in _REQUIRED:
            raise ValueError(f"The {field.replace('_', ' ')} cannot be empty")
        changes[name] = value
    return changes


def _insert_attribute(tag: str, kind: str, name: str, token: str) -> str:
    attributes = _attributes(tag)
    order = _ATTRIBUTE_ORDER.get(kind, [])
    if name in order:
        position = order.index(name)
        for earlier in reversed(
            order[:position]
        ):  # right after the nearest earlier one
            if earlier in attributes:
                at = attributes[earlier].end
                return tag[:at] + token + tag[at:]
        for later in order[position + 1 :]:  # else right before the nearest later one
            if later in attributes:
                at = attributes[later].start
                return tag[:at] + token + tag[at:]
    closing = "/>" if tag.endswith("/>") else ">"  # else at the end
    body = tag[: -len(closing)]
    stripped = body.rstrip()
    return stripped + token + body[len(stripped) :] + closing


def set_attributes(page: str, index: int, changes: dict[str, str | None]) -> str:
    """Set, add or (value None) remove attributes on element `index`. Only its own
    opening tag changes; a bound image's images, and the rest of the page, do not."""
    element = _element(page, index)
    tag = page[element.start : element.open_end]
    for name, value in changes.items():
        current = _attributes(tag).get(name)
        if value is None:
            if current is not None:
                tag = tag[: current.start] + tag[current.end :]
            continue
        text = f'"{_attr(str(value))}"'
        if current is not None and current.value_start is not None:
            tag = tag[: current.value_start] + text + tag[current.value_end :]
        elif current is not None:  # a bare attribute, e.g. <img hidden>
            tag = tag[: current.end] + "=" + text + tag[current.end :]
        else:
            tag = _insert_attribute(tag, element.kind, name, f" {name}={text}")
    return page[: element.start] + tag + page[element.open_end :]


def set_boundimg_images(
    page: str, index: int, images: list[tuple[str, str | None]]
) -> str:
    """Replace a bound image's list of images, written the way boundimg_block writes
    them. `images` is [(src, value_range or None), ...]. The <boundimg> tag itself is kept.
    """
    element = _element(page, index)
    if element.kind != "boundimg":
        raise ValueError("Only a bound image has a list of images")
    indent = _indent_of(page, element.start)
    lines = []
    for src, value_range in images:
        ranged = f'value-range="{_attr(value_range)}" ' if value_range else ""
        lines.append(f'{indent}    <img {ranged}src="{_attr(src)}" />')
    return (
        page[: element.open_end]
        + "\n"
        + "\n".join(lines)
        + "\n"
        + indent
        + "</boundimg>"
        + page[element.end :]
    )
