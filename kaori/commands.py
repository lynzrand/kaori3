import struct


class Command:
    """Base command interface; each subclass implements its own serialization."""

    def to_bytes(self) -> bytes:
        raise NotImplementedError("Subclasses must implement to_bytes()")


class NextPageBoundary(Command):
    """Advance to the next page boundary."""

    def to_bytes(self) -> bytes:
        # 0x0C
        return bytes([0x0C])


class FeedLines(Command):
    def __init__(self, n: int) -> None:
        "Feed n point-lines (0..=255)."
        if not (0 <= n <= 255):
            raise ValueError("FeedLines n must be in 0..=255")
        self.n = n

    def to_bytes(self) -> bytes:
        # 0x1B 0x4A n
        return bytes([0x1B, 0x4A, self.n & 0xFF])


class Initialize(Command):
    """Reset the printer to its initial state."""

    def to_bytes(self) -> bytes:
        # 0x1B 0x40
        return bytes([0x1B, 0x40])


class PrintRow(Command):
    def __init__(self, data: bytes) -> None:
        "Print a row of data; Bytes should be in big-endian bit order."
        max_bytes = 65535 // 8
        if len(data) > max_bytes:
            raise ValueError(
                f"PrintRow data too long: {len(data)} bytes; maximum is {max_bytes}"
            )
        self.data = data

    def to_bytes(self) -> bytes:
        # 0x1F 0x2A nL nH ... ; ((len(data) * 8) as u16) little-endian
        payload = self.data
        n_buf = struct.pack("<H", (len(payload) * 8) & 0xFFFF)
        return bytes([0x1F, 0x2A]) + n_buf + (payload if payload else b"")


class PrintRowWithLeading(Command):
    def __init__(self, m: int, data: bytes) -> None:
        """Print a row of data with 8*m leading zero bits, followed by data. The
        data should be in big-endian bit order."""

        if not (0 <= m <= 191):
            raise ValueError("PrintRowWithLeading m (leading zeros) must be in 0..=191")
        if len(data) > 191:
            raise ValueError(
                f"PrintRowWithLeading data too long: {len(data)} bytes; maximum is 191"
            )
        self.m = m
        self.data = data

    def to_bytes(self) -> bytes:
        # 0x1F 0x2B m n ... ; m leading zeroes, followed by up to 191 bytes of data
        payload = self.data
        n = len(payload)
        return bytes([0x1F, 0x2B, self.m & 0xFF, n & 0xFF]) + (
            payload if n > 0 else b""
        )


class RepeatLine(Command):
    def __init__(self, lines: int) -> None:
        "Repeat the last printed line this many times."
        # Device encodes repeats as value+1; allow 1..=192 lines
        if not (1 <= lines <= 192):
            raise ValueError("RepeatLine lines must be in 1..=192")
        self.lines = lines

    def to_bytes(self) -> bytes:
        # 0x1F 0x2E n ; n = lines - 1 (offset-by-one encoding)
        return bytes([0x1F, 0x2E, (self.lines - 1) & 0xFF])


class SetPrintWidth(Command):
    def __init__(self, n: int) -> None:
        if not (0 <= n <= 255):
            raise ValueError("SetPrintWidth n must be in 0..=255")
        self.n = n

    def to_bytes(self) -> bytes:
        # 0x1F 0x27 0x01 n 0x88
        return bytes([0x1F, 0x27, 0x01, self.n & 0xFF, 0x88])


__all__ = [
    "Command",
    "NextPageBoundary",
    "FeedLines",
    "Initialize",
    "PrintRow",
    "PrintRowWithLeading",
    "RepeatLine",
    "SetPrintWidth",
]
