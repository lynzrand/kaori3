import argparse
from pathlib import Path
import sys
import tempfile
import traceback
from typing import Optional
import webbrowser

from rich.console import Console
from rich.prompt import Prompt

from kaori import render
from kaori.commands import (
    Initialize,
    NextPageBoundary,
    SetPrintWidth,
    PrintRow,
    FeedLines,
)
from kaori import label
from kaori.name_label import NameLabelRenderer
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


def _display_label_preview(img: PIL.Image.Image) -> None:
    """Save and open a preview of the label image for dry-run mode."""
    with tempfile.NamedTemporaryFile("wb", suffix=".png", delete=False) as tmp:
        img.save(tmp, format="PNG")
        preview_path = Path(tmp.name)

    opened = webbrowser.open(preview_path.as_uri())
    notice = f"Dry-run: label preview saved to {preview_path}"
    if opened:
        print(f"{notice} (opened in default viewer)")
    else:
        print(f"{notice}. Open this file manually.")


def _process_label_image(label_img: PIL.Image.Image, dry_run: bool) -> None:
    if dry_run:
        _display_label_preview(label_img)
        return
    rows = render.img_to_rows(label_img)
    _print_label(rows)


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


def cmd_label(args: argparse.Namespace) -> None:
    console = Console()
    console.print(
        "[bold]Label mode[/bold]: enter a name per line. Blank input exits."
    )
    with NameLabelRenderer() as renderer:
        while True:
            try:
                name = Prompt.ask("[green]Name[/green]", console=console).strip()
            except (KeyboardInterrupt, EOFError):
                console.print("\nExiting label mode.")
                break
            if not name:
                console.print("Exiting label mode.")
                break
            label_img = renderer.render_name(name)
            _process_label_image(label_img, args.dry_run)
            action = "Previewed" if args.dry_run else "Printed"
            console.print(f"{action} label for [bold]{name}[/bold].")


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
        "label",
        help="Interactive name-label mode (enter a name per prompt)",
    )
    p_label.add_argument(
        "--dry-run",
        action="store_true",
        help="Render and display labels instead of printing",
    )
    p_label.set_defaults(func=cmd_label)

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
