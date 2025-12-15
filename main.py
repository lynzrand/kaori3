import argparse
import sys
import traceback
from typing import Optional

from kaori import render
from kaori.commands import (
    Initialize,
    NextPageBoundary,
    SetPrintWidth,
    PrintRow,
    FeedLines,
)
from kaori import label
from kaori.usb import get_printer
import PIL.Image
from PIL.Image import Resampling


def _print_rows(rows: list[bytes], width_chars: int, feed_lines: int) -> None:
    """Common routine to send rows to the printer with setup and teardown."""
    width_chars = int(width_chars)
    feed_lines = int(feed_lines)
    with get_printer() as printer:
        printer.write_command(Initialize())
        printer.write_command(SetPrintWidth(width_chars))
        for row in rows:
            printer.write_command(PrintRow(row))
        if feed_lines > 0:
            printer.write_command(FeedLines(feed_lines))


def _print_label(rows: list[bytes]) -> None:
    label_rows = label.normalize_rows(rows)
    with get_printer() as printer:
        printer.write_command(Initialize())
        printer.write_command(NextPageBoundary())
        printer.write_command(SetPrintWidth(label.WIDTH_MM))
        for row in label_rows:
            printer.write_command(PrintRow(row))


def _read_markdown_input(text: Optional[str], file: Optional[str]) -> str:
    """
    Resolve markdown input from one of:
      1) --text/-t argument (highest priority)
      2) file path ("-" means stdin)
      3) stdin (when file is omitted)
    """
    if text is not None:
        return text
    if file is None or file == "-":
        return sys.stdin.read()
    with open(file, "r", encoding="utf-8") as f:
        return f.read()


def cmd_print_md(args: argparse.Namespace) -> None:
    width_chars: int = 48
    width_px = 48 * 8
    md_text = _read_markdown_input(args.text, args.file)
    img = render.render_text(md_text, width_px)
    rows = render.img_to_rows(img)
    _print_rows(rows, width_chars, args.feed)


def cmd_print_label_md(args: argparse.Namespace) -> None:
    width_px = label.WIDTH_PX
    md_text = _read_markdown_input(args.text, args.file)
    img = render.render_text(md_text, width_px)
    label_img = label.to_label_canvas(img)
    rows = render.img_to_rows(label_img)
    _print_label(rows)


def cmd_print_img(args: argparse.Namespace) -> None:
    width_chars: int = 48
    width_px = 48 * 8
    img = PIL.Image.open(args.file).convert("L")
    if img.width != width_px:
        # Maintain aspect ratio while fitting to exact printer width in pixels
        new_height = max(1, round(img.height * (width_px / img.width)))
        img = img.resize((width_px, new_height), resample=Resampling.LANCZOS)
    # Dithering handled in rendering module
    rows = render.img_to_rows(img)
    _print_rows(rows, width_chars, args.feed)


def _add_common_print_options(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--feed",
        type=int,
        default=80,
        help="Feed this many point-lines after printing. Default: 80",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kaori",
        description="Kaori thermal printer CLI (48mm roll or 40x30mm labels)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_md = sub.add_parser("md", help="Print Markdown from --text, file, or stdin")
    _add_common_print_options(p_md)
    p_md.add_argument(
        "file",
        nargs="?",
        help="Markdown file path or '-' for stdin. Omit to read stdin.",
    )
    p_md.add_argument(
        "-t",
        "--text",
        help="Markdown text to print (overrides file/stdin)",
    )
    p_md.set_defaults(func=cmd_print_md)

    p_label = sub.add_parser(
        "label", help="Print Markdown onto a 40mm x 30mm label (320x240px)"
    )
    p_label.add_argument(
        "file",
        nargs="?",
        help="Markdown file path or '-' for stdin. Omit to read stdin.",
    )
    p_label.add_argument(
        "-t",
        "--text",
        help="Markdown text to print (overrides file/stdin)",
    )
    p_label.set_defaults(func=cmd_print_label_md)

    p_img = sub.add_parser("img", help="Print a raster image from file")
    _add_common_print_options(p_img)
    p_img.add_argument("file", help="Path to the image file")
    p_img.set_defaults(func=cmd_print_img)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception:
        # Provide a clean CLI error message and non-zero exit
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
