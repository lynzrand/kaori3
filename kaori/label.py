import PIL.Image
import PIL.ImageOps
from PIL.Image import Resampling

DOTS_PER_MM = 8
WIDTH_MM = 40
HEIGHT_MM = 30
WIDTH_PX = WIDTH_MM * DOTS_PER_MM
HEIGHT_PX = HEIGHT_MM * DOTS_PER_MM
ROW_BYTES = WIDTH_PX // 8


def to_label_canvas(img: PIL.Image.Image) -> PIL.Image.Image:
    """Scale and center an image onto a 40mm x 30mm (320x240px) canvas."""
    grayscale = img.convert("L") if img.mode != "L" else img
    fitted = PIL.ImageOps.contain(
        grayscale, (WIDTH_PX, HEIGHT_PX), method=Resampling.LANCZOS
    )
    canvas = PIL.Image.new("L", (WIDTH_PX, HEIGHT_PX), color=255)
    offset = (
        (WIDTH_PX - fitted.width) // 2,
        (HEIGHT_PX - fitted.height) // 2,
    )
    canvas.paste(fitted, offset)
    return canvas


def normalize_rows(rows: list[bytes]) -> list[bytes]:
    """
    Ensure row count matches the label height, padding with blank rows as needed.
    Raises if any row is the wrong width.
    """
    normalized: list[bytes] = []
    blank_row = bytes(ROW_BYTES)
    for row in rows[:HEIGHT_PX]:
        if len(row) != ROW_BYTES:
            raise ValueError(
                f"Row width {len(row)} does not match label width {ROW_BYTES}"
            )
        normalized.append(row)

    while len(normalized) < HEIGHT_PX:
        normalized.append(blank_row)

    return normalized
