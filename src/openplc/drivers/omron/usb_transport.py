"""PyUSB / libusb transport for Omron SYSMAC USB PLCs (OS-agnostic)."""

from __future__ import annotations

import time

import usb.core
import usb.util

from openplc.core.driver import PlcAccessDeniedError, PlcTransport, PlcTransportError
from openplc.core.host_usb import diagnose_usb_access_failure
from openplc.core.models import UsbDeviceDescriptor, UsbEndpointInfo

OMRON_VID = 0x0590
OMRON_CP1E_PID = 0x005B


def _get_libusb_backend():
    """Return libusb1 backend from libusb-package when available, else None (system libusb)."""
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
        if dev is not None:
            base.backend_available = True
    except usb.core.NoBackendError as exc:
        base.backend_available = False
        base.error = f"No libusb backend available: {exc}"
        return base
    except Exception as exc:
        base.error = f"USB enumeration error: {exc}"
        return base

    if dev is None:
        base.error = diagnose_usb_access_failure(vid=vid, pid=pid)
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
        try:
            cfg = dev.get_active_configuration()
        except usb.core.USBError:
            cfg = dev[0]

        base.configuration_value = getattr(cfg, "bConfigurationValue", None)
        endpoints: list[UsbEndpointInfo] = []
        for intf in cfg:
            if base.interface_number is None:
                base.interface_number = getattr(intf, "bInterfaceNumber", None)
                base.alternate_setting = getattr(intf, "bAlternateSetting", None)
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
        base.error = diagnose_usb_access_failure(vid=vid, pid=pid, usb_error=str(exc))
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
            raise PlcAccessDeniedError(diagnose_usb_access_failure(vid=self.vid, pid=self.pid))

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
            self.drain_in(timeout_ms=30)
        except PlcTransportError:
            usb.util.dispose_resources(dev)
            raise
        except usb.core.USBError as exc:
            usb.util.dispose_resources(dev)
            raise PlcAccessDeniedError(
                diagnose_usb_access_failure(vid=self.vid, pid=self.pid, usb_error=str(exc))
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

    def drain_in(self, timeout_ms: int = 50, read_size: int = 512) -> bytes:
        """Read and discard any stale bytes (and ZLPs) waiting on the Bulk IN endpoint."""
        if not self.is_open:
            return b""
        chunks: list[bytes] = []
        deadline = time.monotonic() + max(0.25, timeout_ms / 1000.0 * 4)
        while time.monotonic() < deadline:
            try:
                data = bytes(self._ep_in.read(read_size, timeout=timeout_ms))
                if data:
                    chunks.append(data)
            except usb.core.USBTimeoutError:
                break
            except usb.core.USBError:
                break
        return b"".join(chunks)

    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 512) -> bytes:
        if not self.is_open:
            raise PlcTransportError("USB transport is not open. Call connect() first.")

        try:
            written = self._ep_out.write(payload, timeout=timeout_ms)
            if written != len(payload):
                raise PlcTransportError(
                    f"Partial USB write: wrote {written} of {len(payload)} bytes."
                )

            deadline = time.monotonic() + (timeout_ms / 1000.0)
            buf = bytearray()

            while True:
                remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
                chunk = bytes(self._ep_in.read(read_size, timeout=remaining_ms))
                if not chunk:
                    if time.monotonic() >= deadline:
                        raise PlcTransportError(
                            f"USB exchange timed out after {timeout_ms} ms (empty IN packets)."
                        )
                    continue

                buf.extend(chunk)
                # If this is an Omron Toolbus frame (0xAB <len16_be>), wait until full frame arrives
                if buf[0] == 0xAB and len(buf) >= 3:
                    expected_total = 3 + int.from_bytes(buf[1:3], "big")
                    if len(buf) >= expected_total:
                        break
                    if time.monotonic() >= deadline:
                        break
                else:
                    break

            return bytes(buf)
        except usb.core.USBTimeoutError as exc:
            raise PlcTransportError(f"USB exchange timed out after {timeout_ms} ms: {exc}") from exc
        except usb.core.USBError as exc:
            raise PlcTransportError(f"USB transfer error: {exc}") from exc
