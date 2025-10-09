#!/usr/bin/env python3
import sys
import struct
from typing import Tuple, Any, cast
import usb.core
import usb.util

# Mirror of the Rust constants
PRINTER_VENDOR: int = 0x3533
PRINTER_PRODUCT: int = 0x5A11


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


def find_printer() -> Tuple[usb.core.Device, Any, Any]:
    """
    Find the USB device, claim the interface with class 0x07 (Printer),
    and locate an OUT + BULK endpoint, mirroring the Rust logic.
    """
    dev = usb.core.find(idVendor=PRINTER_VENDOR, idProduct=PRINTER_PRODUCT)
    if dev is None:
        raise RuntimeError("No printer found")

    dev = cast(usb.core.Device, dev)

    # Ensure configuration is set
    dev.set_configuration()
    cfg = dev.get_active_configuration()

    # Find interface classed "Printer" (0x07)
    printer_intf: Any = None
    for intf in cfg:
        if intf.bInterfaceClass == 0x07:
            printer_intf = intf
            break
    if printer_intf is None:
        raise RuntimeError("No printer interface found")

    # Detach kernel driver if active (Linux/macOS); safe no-op on Windows
    try:
        if dev.is_kernel_driver_active(printer_intf.bInterfaceNumber):
            dev.detach_kernel_driver(printer_intf.bInterfaceNumber)
    except (NotImplementedError, AttributeError, usb.core.USBError):
        # Some backends/OS may not support this; continue
        pass

    # Claim interface
    usb.util.claim_interface(dev, printer_intf.bInterfaceNumber)

    # Find OUT + BULK endpoint
    out_ep: Any = usb.util.find_descriptor(
        printer_intf,
        custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress)
        == usb.util.ENDPOINT_OUT
        and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK,
    )

    if out_ep is None:
        raise RuntimeError("No OUT BULK endpoint found")

    return dev, printer_intf, out_ep


def main() -> int:
    try:
        dev, intf, ep = find_printer()
    except Exception as e:
        print(f"USB init error: {e}", file=sys.stderr)
        return 1

    # Informational output similar to the Rust program
    try:
        bus = getattr(dev, "bus", None)
        addr = getattr(dev, "address", None)
        if bus is not None and addr is not None:
            print(f"Printer found at bus {bus}, address {addr}")
        else:
            print("Printer found")
    except Exception:
        print("Printer found")

    print(
        f"Using interface #{intf.bInterfaceNumber} class=0x{intf.bInterfaceClass:02X}"
    )
    print(
        f"Using endpoint address=0x{ep.bEndpointAddress:02X} max_packet_size={ep.wMaxPacketSize}"
    )

    # Create data buffer (48 bytes of 0x33)
    buffer = bytes([0x33] * 48)

    # Mirror the Rust command sequence
    cmds = [
        Initialize(),
        SetPrintWidth(48),
        PrintRow(buffer),
        RepeatLine(100),
        FeedLines(80),
    ]

    try:
        for cmd in cmds:
            payload = cmd.to_bytes()
            if payload:
                # Write to the BULK OUT endpoint; libusb splits large buffers as needed
                ep.write(payload)
        # No explicit flush in PyUSB; writes are synchronous
    except usb.core.USBError as e:
        print(f"USB write error: {e}", file=sys.stderr)
        try:
            usb.util.release_interface(dev, intf.bInterfaceNumber)
            usb.util.dispose_resources(dev)
        except Exception:
            pass
        return 1

    # Cleanup
    try:
        usb.util.release_interface(dev, intf.bInterfaceNumber)
    except Exception:
        pass
    usb.util.dispose_resources(dev)

    return 0


if __name__ == "__main__":
    sys.exit(main())
