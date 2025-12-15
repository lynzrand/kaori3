from __future__ import annotations

from dataclasses import dataclass
from html import escape
from io import BytesIO
import tempfile
from typing import Optional

import PIL.Image
import playwright.sync_api as PS

from kaori import label

PADDING_MM = 3
TEXT_MIN_HEIGHT_MM = 5
PADDING_PX = PADDING_MM * label.DOTS_PER_MM
TEXT_MIN_HEIGHT_PX = TEXT_MIN_HEIGHT_MM * label.DOTS_PER_MM
PAGE_ID_FONT_SIZE_PX = 16

_STYLE = f"""
@font-face {{
    font-family: "GNU Unifont";
    src: local("GNU Unifont"), local("Unifont");
}}

html, body {{
    margin: 0;
    padding: 0;
    width: {label.WIDTH_PX}px;
    height: {label.HEIGHT_PX}px;
    background: #ffffff;
    color: #000000;
    font-family: "GNU Unifont";
}}

body {{
    display: flex;
}}

#label {{
    padding: {PADDING_PX}px;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    justify-content: flex-start;
    width: 100%;
    height: 100%;
}}

#name {{
    font-size: {TEXT_MIN_HEIGHT_PX}px;
    line-height: 1.05;
    text-align: left;
}}

#page-id {{
    margin-top: auto;
    font-size: {PAGE_ID_FONT_SIZE_PX}px;
    line-height: 1.2;
    letter-spacing: 0.1em;
}}
"""


def _build_html(name: str, page_code: Optional[str]) -> str:
    safe_name = escape(name, quote=False)
    code_html = (
        f'<div id="page-id">{escape(page_code, quote=False)}</div>' if page_code else ""
    )
    return f"""<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8" />
    <style>{_STYLE}</style>
  </head>
  <body>
    <div id="label">
      <div id="name">{safe_name}</div>
      {code_html}
    </div>
  </body>
</html>
"""


@dataclass
class NameLabelRenderer:
    """Render name labels using a persistent Chromium instance."""

    _playwright: Optional[PS.Playwright] = None
    _context: Optional[PS.BrowserContext] = None
    _tmpdir: Optional[tempfile.TemporaryDirectory[str]] = None
    _page: Optional[PS.Page] = None

    def __post_init__(self) -> None:
        self._playwright = PS.sync_playwright().start()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._context = self._playwright.chromium.launch_persistent_context(
            self._tmpdir.name,
            headless=True,
            viewport=PS.ViewportSize(width=label.WIDTH_PX, height=label.HEIGHT_PX),
        )
        self._page = self._context.new_page()

    def close(self) -> None:
        if self._page is not None:
            self._page.close()
            self._page = None
        if self._context is not None:
            self._context.close()
            self._context = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None
        if self._tmpdir is not None:
            self._tmpdir.cleanup()
            self._tmpdir = None

    def __enter__(self) -> "NameLabelRenderer":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def render_label(self, name: str, page_code: Optional[str]) -> PIL.Image.Image:
        if self._page is None:
            raise RuntimeError("Renderer is closed")
        markup = _build_html(name, page_code)
        self._page.set_content(markup)
        self._page.evaluate("document.fonts.ready")
        screenshot = self._page.screenshot(type="png", full_page=False)
        return PIL.Image.open(BytesIO(screenshot)).convert("L")
