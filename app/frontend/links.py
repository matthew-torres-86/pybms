"""
The rules for sending a signed-out visitor to the login page.

Pure Python (no web framework), so the rules can be tested on their own.
"""

from __future__ import annotations

from urllib.parse import urlencode

LOGIN_PATH = "/login"


def wants_html(method: str, path: str, accept: str) -> bool:
    """Is this a person navigating to a page (send them to the login page), as opposed to
    the page's own scripts or another program calling an API (answer them with a plain 401)?

    Browsers ask for pages with an Accept header that includes text/html; fetch() calls
    for JSON and the live-values stream do not."""
    return (
        method == "GET"
        and not path.startswith("/api/")
        and "text/html" in accept.lower()
    )


def login_url(path: str, query: str = "") -> str:
    """The login page, remembering where the visitor was going. The home page needs no reminder."""
    target = f"{path}?{query}" if query else path
    if target in ("", "/"):
        return LOGIN_PATH
    return f"{LOGIN_PATH}?{urlencode({'next': target})}"


def safe_next(value: str | None, default: str = "/") -> str:
    """Where to go after signing in. Only an address on this site is accepted: a path that
    starts with a single "/". Anything else (another site, "//evil.example", a backslash trick,
    control characters) gives `default`.

    Use this in the login handler wherever it honours the `next` value."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return default
    if "\\" in value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return default
    return value
