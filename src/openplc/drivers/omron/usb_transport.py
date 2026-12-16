"""PyUSB / libusb transport for Omron SYSMAC USB PLCs."""

from __future__ import annotations

import usb.core
import usb.util

from openplc.core.driver import PlcAccessDeniedError, PlcTransport, PlcTransportError
from openplc.core.models import UsbDeviceDescriptor, UsbEndpointInfo
from openplc.core.pnp_windows import diagnose_omron_pnp_device, query_omron_pnp_devices

OMRON_VID = 0x0590
OMRON_CP1E_PID = 0x005B


def _get_libusb_backend():
    """Return libusb1 backend from libusb-package when available."""
    try:
        import libusb_package

        backend = libusb_package.get_libusb1_backend()
        if backend is not None:
            return backend
    except Exception:
        pass
    return None


def _transfer_type_name(bm_attributes: int) -> str:
    transfer_code = bm_attributes & 0x03
    return {
        0: "CONTROL",
        1: "ISOCHRONOUS",
        2: "BULK",
        3: "INTERRUPT",
    }.get(transfer_code, f"UNKNOWN({transfer_code})")


def _safe_usb_string(dev: usb.core.Device, index: int) -> str | None:
    if not index:
        return None
    try:
        return usb.util.get_string(dev, index)
    except Exception:
        return None


def inspect_usb_device(vid: int = OMRON_VID, pid: int = OMRON_CP1E_PID) -> UsbDeviceDescriptor:
    """Inspect USB descriptors and libusb accessibility for the target VID/PID."""
    backend = _get_libusb_backend()
    base = UsbDeviceDescriptor(
        vendor_id=vid,
        product_id=pid,
        vendor_hex=f"0x{vid:04X}",
        product_hex=f"0x{pid:04X}",
        backend_available=backend is not None,
    )

    try:
        dev = usb.core.find(idVendor=vid, idProduct=pid, backend=backend)
    except usb.core.NoBackendError as exc:
        base.backend_available = False
        base.error = f"No libusb backend available: {exc}"
        return base
    except Exception as exc:
        base.error = f"USB enumeration error: {exc}"
        return base

    if dev is None:
        # Cross-check Windows PnP to explain why libusb could not enumerate it
        pnp_matches = [
            d for d in query_omron_pnp_devices() if d.vid == vid and d.pid == pid
        ]
        if pnp_matches:
            _, summary, notes = diagnose_omron_pnp_device(pnp_matches[0])
            base.error = f"Device present in Windows PnP but not accessible to libusb. {summary} {' '.join(notes)}"
        else:
            base.error = f"No USB device found matching VID=0x{vid:04X}, PID=0x{pid:04X}."
        return base

    base.bus = getattr(dev, "bus", None)
    base.address = getattr(dev, "address", None)
    base.device_class = getattr(dev, "bDeviceClass", None)
    base.device_subclass = getattr(dev, "bDeviceSubClass", None)
    base.device_protocol = getattr(dev, "bDeviceProtocol", None)
    base.manufacturer = _safe_usb_string(dev, getattr(dev, "iManufacturer", 0))
    base.product = _safe_usb_string(dev, getattr(dev, "iProduct", 0))
    base.serial_number = _safe_usb_string(dev, getattr(dev, "iSerialNumber", 0))

    try:
        cfg = dev.get_active_configuration()
        endpoints: list[UsbEndpointInfo] = []
        for intf in cfg:
            for ep in intf:
                direction = (
                    "IN"
                    if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN
                    else "OUT"
                )
                endpoints.append(
                    UsbEndpointInfo(
                        address=ep.bEndpointAddress,
                        direction=direction,
                        transfer_type=_transfer_type_name(ep.bmAttributes),
                        max_packet_size=ep.wMaxPacketSize,
                    )
                )
        base.endpoints = endpoints
        base.accessible = True
    except usb.core.USBError as exc:
        pnp_matches = [
            d for d in query_omron_pnp_devices() if d.vid == vid and d.pid == pid
        ]
        if pnp_matches:
            _, summary, notes = diagnose_omron_pnp_device(pnp_matches[0])
            base.error = f"USB descriptor read blocked ({exc}). {summary} {' '.join(notes)}"
        else:
            base.error = f"USB descriptor read failed ({exc}). Ensure WinUSB/libusbK driver is bound."
    finally:
        try:
            usb.util.dispose_resources(dev)
        except Exception:
            pass

    return base


class OmronUsbTransport(PlcTransport):
    """USB bulk endpoint transport for Omron SYSMAC PLCs."""

    def __init__(
        self,
        vid: int = OMRON_VID,
        pid: int = OMRON_CP1E_PID,
        interface_number: int = 0,
    ) -> None:
        self.vid = vid
        self.pid = pid
        self.interface_number = interface_number
        self._dev: usb.core.Device | None = None
        self._ep_in = None
        self._ep_out = None

    @property
    def is_open(self) -> bool:
        return self._dev is not None and self._ep_in is not None and self._ep_out is not None

    def open(self) -> None:
        if self.is_open:
            return

        backend = _get_libusb_backend()
        try:
            dev = usb.core.find(idVendor=self.vid, idProduct=self.pid, backend=backend)
        except usb.core.NoBackendError as exc:
            raise PlcTransportError(f"No libusb backend available: {exc}") from exc

        if dev is None:
            desc = inspect_usb_device(self.vid, self.pid)
            raise PlcAccessDeniedError(
                desc.error
                or f"Omron USB device 0x{self.vid:04X}:0x{self.pid:04X} could not be opened."
            )

        try:
            try:
                if dev.is_kernel_driver_active(self.interface_number):
                    dev.detach_kernel_driver(self.interface_number)
            except (NotImplementedError, usb.core.USBError):
                pass

            try:
                cfg = dev.get_active_configuration()
            except usb.core.USBError:
                dev.set_configuration()
                cfg = dev.get_active_configuration()

            intf = cfg[(self.interface_number, 0)]
            ep_out = usb.util.find_descriptor(
                intf,
                custom_match=lambda e: (
                    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT
                    and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK
                ),
            )
            ep_in = usb.util.find_descriptor(
                intf,
                custom_match=lambda e: (
                    usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN
                    and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK
                ),
            )

            if ep_out is None or ep_in is None:
                raise PlcTransportError(
                    f"Bulk IN/OUT endpoints not found on USB interface {self.interface_number}."
                )

            usb.util.claim_interface(dev, self.interface_number)
            self._dev = dev
            self._ep_out = ep_out
            self._ep_in = ep_in
        except PlcTransportError:
            usb.util.dispose_resources(dev)
            raise
        except usb.core.USBError as exc:
            usb.util.dispose_resources(dev)
            desc = inspect_usb_device(self.vid, self.pid)
            raise PlcAccessDeniedError(
                f"Failed to open Omron USB interface ({exc}). {desc.error or ''}".strip()
            ) from exc

    def close(self) -> None:
        if self._dev is not None:
            try:
                usb.util.release_interface(self._dev, self.interface_number)
            except Exception:
                pass
            try:
                usb.util.dispose_resources(self._dev)
            except Exception:
                pass
        self._dev = None
        self._ep_in = None
        self._ep_out = None

    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 512) -> bytes:
        if not self.is_open:
            raise PlcTransportError("USB transport is not open. Call connect() first.")

        try:
            written = self._ep_out.write(payload, timeout=timeout_ms)
            if written != len(payload):
                raise PlcTransportError(
                    f"Partial USB write: wrote {written} of {len(payload)} bytes."
                )
            raw = self._ep_in.read(read_size, timeout=timeout_ms)
            return bytes(raw)
        except usb.core.USBTimeoutError as exc:
            raise PlcTransportError(f"USB exchange timed out after {timeout_ms} ms: {exc}") from exc
        except usb.core.USBError as exc:
            raise PlcTransportError(f"USB transfer error: {exc}") from exc
