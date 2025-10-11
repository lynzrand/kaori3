from io import BytesIO
import tempfile
from typing import cast
import lxml.html
from lxml.html import builder as E
import marko
import playwright.sync_api as PS
import PIL
import PIL.Image
import PIL.ImagePalette
from PIL.Image import Dither
import PIL.ImageEnhance

STYLE = """\
body {
    font-family: "Inter", "Noto Sans SC", "Source Han Sans CN", sans-serif;
    font-weight: 600;
    font-size: 24px;
    line-height: 1;
    margin: 0;
    margin-bottom: auto;
    padding: 0;
    height: auto;
}

pre, code {
    font-family: "Iosevka Dust", "Iosevka";
}
"""


def mk_template(t: str) -> str:
    md_parsed = marko.convert(t)
    lxml_md = lxml.html.fromstring(md_parsed)

    doc = E.HTML(
        E.HEAD(
            E.META(charset="utf-8"),
            E.META(name="viewport", content="width=device-width, initial-scale=1"),
            E.STYLE(STYLE),
        ),
        E.BODY(lxml_md),
    )
    return cast(str, lxml.html.tostring(doc, encoding="unicode"))


def choose_a_browser_for_me(p: PS.Playwright) -> PS.BrowserType:
    browsers = [
        ("chromium", p.chromium),
        ("firefox", p.firefox),
        ("webkit", p.webkit),
    ]
    for name, browser in browsers:
        try:
            browser.launch()
            print(f"Using {name} browser")
            return browser
        except Exception as e:
            print(f"Failed to launch {name} browser: {e}")
    raise RuntimeError("No browsers could be launched")


def img_to_rows(img: PIL.Image.Image) -> list[bytes]:
    """Convert an image to thermal-printer rows.
    - If not 1-bit, convert to L, darken slightly, then Floyd–Steinberg dither to 1-bit.
    - Output rows are bytes in big-endian bit order (1=black).
    """
    # Ensure 1-bit with pre-dither adjustments
    if img.mode != "1":
        if img.mode != "L":
            img = img.convert("L")
        # Darken to avoid light dithers that print poorly
        # img = PIL.ImageEnhance.Brightness(img).enhance(0.9)
        img = PIL.ImageEnhance.Contrast(img).enhance(1.5)
        img = img.convert("1", dither=Dither.FLOYDSTEINBERG)

    width, height = img.size

    rows: list[bytes] = []
    for y in range(height):
        scratch = img.crop((0, y, width, y + 1))
        row_bytes = scratch.tobytes(encoder_name="raw")
        row_bytearr = bytearray(row_bytes)
        for i in range(len(row_bytearr)):
            row_bytearr[i] = ~row_bytearr[i] & 0xFF
        rows.append(bytes(row_bytearr))

    return rows


def render_text(t: str, width_px: int) -> list[bytes]:
    """
    Renders the given text interpreted as Markdown, and output a list of byte
    buffers, each representing a line of the rendered text in 1-bit big-endian
    format.
    """

    template = mk_template(t)

    with PS.sync_playwright() as p:
        browser = choose_a_browser_for_me(p)
        with tempfile.TemporaryDirectory() as tmpdir:
            context = browser.launch_persistent_context(
                tmpdir,
                headless=True,
                viewport=PS.ViewportSize(width=width_px, height=1),
            )
            page = context.new_page()
            page.set_content(template)
            # Wait for fonts to load
            page.evaluate("document.fonts.ready")
            # Set viewport height to full page height
            screenshot = page.screenshot(type="png", full_page=True)

            context.close()

    # Parse the PNG to in-memory buffer
    img = PIL.Image.open(BytesIO(screenshot)).convert("L")

    rows = img_to_rows(img)
    return rows
