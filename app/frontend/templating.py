"""
The templates for the app pages (app/frontend/templates).

Uses Jinja2 directly, with escaping ON for everything, so a device called
"<script>" shows as text. Undefined names are an error rather than a blank, so a
typo in a template fails the tests instead of quietly showing nothing.
"""

from __future__ import annotations

from pathlib import Path

import jinja2

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
    autoescape=True,
    undefined=jinja2.StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


def render(name: str, **context) -> str:
    return env.get_template(name).render(**context)
