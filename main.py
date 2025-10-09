from kaori.commands import (
    Initialize,
    SetPrintWidth,
    PrintRow,
    RepeatLine,
    FeedLines,
)
from kaori.usb import get_printer


def main():
    printer = get_printer()

    buffer = bytes([0x33] * 48)

    # Mirror the Rust command sequence
    cmds = [
        Initialize(),
        SetPrintWidth(48),
        PrintRow(buffer),
        RepeatLine(100),
        FeedLines(80),
    ]

    for cmd in cmds:
        printer.write_command(cmd)


if __name__ == "__main__":
    main()
