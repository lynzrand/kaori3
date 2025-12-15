from typing import Tuple, Any, cast
import usb.core
import usb.util

from kaori.commands import Command

PRINTER_VENDOR: int = 0x3533
PRINTER_PRODUCT: int = 0x5A11


def find_printer() -> Tuple[usb.core.Device, Any, Any]:
    """
    Find the USB device, claim the interface with class 0x07 (Printer),
    and locate an OUT + BULK endpoint, mirroring the Rust logic.
    """
    dev = usb.core.find(idVendor=PRINTER_VENDOR, idProduct=PRINTER_PRODUCT)
    if dev is None:
        raise RuntimeError("No printer found")

    dev = cast(usb.core.Device, dev)

    for intf in dev.get_active_configuration():
        i = intf.bInterfaceNumber
        if dev.is_kernel_driver_active(i):
            dev.detach_kernel_driver(i)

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


def get_printer() -> "Printer":
    dev, intf, ep = find_printer()
    return Printer(dev, intf, ep)


class Printer:
    def __init__(self, device: usb.core.Device, interface: Any, endpoint: Any) -> None:
        self.device = device
        self.interface = interface
        self.endpoint = endpoint

    def write(self, data: bytes) -> int:
        """Write data to the printer's OUT BULK endpoint."""
        return self.endpoint.write(data)

    def write_command(self, cmd: Command) -> int:
        """Write a Command to the printer."""
        payload = cmd.to_bytes()
        if not payload:
            return 0
        return self.endpoint.write(payload)

    def close(self) -> None:
        """Release the interface and dispose of resources."""
        usb.util.release_interface(self.device, self.interface.bInterfaceNumber)
        usb.util.dispose_resources(self.device)

    def __enter__(self) -> "Printer":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
