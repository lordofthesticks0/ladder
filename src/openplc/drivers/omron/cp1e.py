"""Omron CP1E PLC driver over USB/FINS."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from openplc.core.driver import PlcDriver, PlcProtocolError, PlcTransport
from openplc.core.models import (
    DiscoveredDevice,
    PlcInfo,
    PlcStatus,
    ProbeAttempt,
    ReadResult,
    TransportType,
    WriteResult,
)
from openplc.core.pnp_windows import diagnose_omron_pnp_device, query_omron_pnp_devices
from openplc.core.registry import registry
from openplc.drivers.omron.fins import (
    FinsHeader,
    build_controller_data_read,
    build_controller_status_read,
    build_memory_area_read,
    build_memory_area_write,
    decode_word_values,
    parse_controller_data_read,
    parse_controller_status_read,
    parse_fins_response,
)
from openplc.drivers.omron.memory_map import validate_cp1e_address
from openplc.drivers.omron.usb_framing import (
    DEFAULT_PROBE_PROFILES,
    OmronAbFraming,
    UsbFraming,
    build_read_only_probe_plan,
    format_hex_dump,
)
from openplc.drivers.omron.usb_transport import (
    OMRON_CP1E_PID,
    OMRON_VID,
    OmronUsbTransport,
    inspect_usb_device,
)


@registry.register
class OmronCP1EDriver(PlcDriver):
    """Driver for Omron CP1E series PLCs (targeting CP1E-E20SDR-A over USB)."""

    name = "omron_cp1e"
    vendor = "Omron"
    supported_models = ("CP1E-E20SDR-A", "CP1E-E", "CP1E-N", "CP1E-NA")

    def __init__(
        self,
        transport: PlcTransport | None = None,
        framing: UsbFraming | None = None,
        fins_header: FinsHeader | None = None,
        transport_type: TransportType = TransportType.USB,
    ) -> None:
        self.transport: PlcTransport = transport or OmronUsbTransport()
        self.framing: UsbFraming = framing or OmronAbFraming()
        self.fins_header: FinsHeader = fins_header or FinsHeader()
        self.transport_type = transport_type
        self._sid = self.fins_header.sid

    def _next_header(self) -> FinsHeader:
        self._sid = (self._sid + 1) & 0xFF
        return FinsHeader(
            icf=self.fins_header.icf,
            rsv=self.fins_header.rsv,
            gct=self.fins_header.gct,
            dna=self.fins_header.dna,
            da1=self.fins_header.da1,
            da2=self.fins_header.da2,
            sna=self.fins_header.sna,
            sa1=self.fins_header.sa1,
            sa2=self.fins_header.sa2,
            sid=self._sid,
        )

    @classmethod
    def discover(cls) -> list[DiscoveredDevice]:
        devices: list[DiscoveredDevice] = []
        pnp_devices = query_omron_pnp_devices()
        usb_desc = inspect_usb_device(OMRON_VID, OMRON_CP1E_PID)

        if pnp_devices:
            for pnp in pnp_devices:
                ready, summary, notes = diagnose_omron_pnp_device(pnp)
                if usb_desc.accessible and not ready:
                    ready = True
                    summary = "Accessible via libusb."
                devices.append(
                    DiscoveredDevice(
                        vendor=cls.vendor,
                        model_hint="CP1E / SYSMAC PLC",
                        driver_name=cls.name,
                        transport=TransportType.USB,
                        identifier=pnp.pnp_device_id,
                        friendly_name=pnp.name,
                        vid=pnp.vid,
                        pid=pnp.pid,
                        driver_service=pnp.service,
                        windows_status=pnp.status,
                        windows_error_code=pnp.error_code,
                        ready=ready,
                        diagnostics=summary,
                        notes=notes,
                    )
                )
            return devices

        if usb_desc.accessible:
            devices.append(
                DiscoveredDevice(
                    vendor=cls.vendor,
                    model_hint=usb_desc.product or "CP1E / SYSMAC PLC",
                    driver_name=cls.name,
                    transport=TransportType.USB,
                    identifier=f"USB:{usb_desc.vendor_hex}:{usb_desc.product_hex}",
                    friendly_name=usb_desc.product or "OMRON SYSMAC PLC Device",
                    vid=usb_desc.vendor_id,
                    pid=usb_desc.product_id,
                    ready=True,
                    diagnostics="Accessible via libusb.",
                )
            )
        return devices

    def connect(self) -> None:
        self.transport.open()

    def disconnect(self) -> None:
        self.transport.close()

    def raw_exchange(self, payload: bytes, timeout_ms: int = 2000) -> bytes:
        return self.transport.exchange(payload, timeout_ms=timeout_ms)

    def _fins_exchange(
        self,
        fins_frame: bytes,
        expected_mrc: int,
        expected_src: int,
        expected_sid: int,
        timeout_ms: int = 2000,
    ):
        wrapped = self.framing.wrap(fins_frame)
        raw_reply = self.transport.exchange(wrapped, timeout_ms=timeout_ms)
        unwrapped = self.framing.unwrap(raw_reply)
        return parse_fins_response(
            unwrapped,
            expected_mrc=expected_mrc,
            expected_src=expected_src,
            expected_sid=expected_sid,
        )

    def get_info(self) -> PlcInfo:
        hdr = self._next_header()
        cmd = build_controller_data_read(header=hdr)
        resp = self._fins_exchange(cmd, 0x05, 0x01, hdr.sid)
        return parse_controller_data_read(resp, transport=self.transport_type)

    def get_status(self) -> PlcStatus:
        hdr = self._next_header()
        cmd = build_controller_status_read(header=hdr)
        resp = self._fins_exchange(cmd, 0x06, 0x01, hdr.sid)
        return parse_controller_status_read(resp)

    def read_memory(self, area: str, address: int, count: int = 1) -> ReadResult:
        spec, area_code = validate_cp1e_address(area, address, count=count, is_bit=False)
        hdr = self._next_header()
        cmd = build_memory_area_read(area_code, address, count=count, bit=0, header=hdr)
        resp = self._fins_exchange(cmd, 0x01, 0x01, hdr.sid)
        values = decode_word_values(resp.data, count)
        return ReadResult(
            area=spec.canonical_name,
            address=address,
            count=count,
            values=values,
            hex_values=[f"0x{v:04X}" for v in values],
            raw_response_hex=resp.raw.hex(" "),
        )

    def write_memory(
        self,
        area: str,
        address: int,
        values: list[int],
        dry_run: bool = False,
    ) -> WriteResult:
        spec, area_code = validate_cp1e_address(area, address, count=len(values), is_bit=False)
        hdr = self._next_header()
        cmd = build_memory_area_write(area_code, address, values, bit=0, is_bit=False, header=hdr)
        if dry_run:
            return WriteResult(
                area=spec.canonical_name,
                address=address,
                values=values,
                dry_run=True,
                acknowledged=False,
                raw_response_hex=self.framing.wrap(cmd).hex(" "),
            )

        resp = self._fins_exchange(cmd, 0x01, 0x02, hdr.sid)
        return WriteResult(
            area=spec.canonical_name,
            address=address,
            values=values,
            dry_run=False,
            acknowledged=resp.is_ok,
            raw_response_hex=resp.raw.hex(" "),
        )

    def read_bit(self, area: str, word: int, bit: int) -> bool:
        _, area_code = validate_cp1e_address(area, word, count=1, bit=bit, is_bit=True)
        hdr = self._next_header()
        cmd = build_memory_area_read(area_code, word, count=1, bit=bit, header=hdr)
        resp = self._fins_exchange(cmd, 0x01, 0x01, hdr.sid)
        if not resp.data:
            raise PlcProtocolError("Empty payload returned from FINS bit read.")
        return bool(resp.data[0] & 0x01)

    def write_bit(
        self,
        area: str,
        word: int,
        bit: int,
        value: bool,
        dry_run: bool = False,
    ) -> WriteResult:
        spec, area_code = validate_cp1e_address(area, word, count=1, bit=bit, is_bit=True)
        hdr = self._next_header()
        cmd = build_memory_area_write(
            area_code,
            word,
            [1 if value else 0],
            bit=bit,
            is_bit=True,
            header=hdr,
        )
        if dry_run:
            return WriteResult(
                area=spec.canonical_name,
                address=word,
                bit=bit,
                values=[1 if value else 0],
                dry_run=True,
                acknowledged=False,
                raw_response_hex=self.framing.wrap(cmd).hex(" "),
            )

        resp = self._fins_exchange(cmd, 0x01, 0x02, hdr.sid)
        return WriteResult(
            area=spec.canonical_name,
            address=word,
            bit=bit,
            values=[1 if value else 0],
            dry_run=False,
            acknowledged=resp.is_ok,
            raw_response_hex=resp.raw.hex(" "),
        )

    def probe_framing(
        self,
        profiles: tuple[UsbFraming, ...] = DEFAULT_PROBE_PROFILES,
        capture_dir: Path | None = None,
        timeout_ms: int = 1500,
    ) -> list[ProbeAttempt]:
        """Run read-only FINS 05 01 probes across candidate USB framing profiles."""
        hdr = self._next_header()
        plan = build_read_only_probe_plan(profiles=profiles, header=hdr)
        attempts: list[ProbeAttempt] = []

        for profile, tx_bytes in plan:
            try:
                rx_bytes = self.transport.exchange(tx_bytes, timeout_ms=timeout_ms)
                unwrapped = profile.unwrap(rx_bytes)
                resp = parse_fins_response(unwrapped, expected_mrc=0x05, expected_src=0x01)
                info = parse_controller_data_read(resp, transport=self.transport_type)
                attempts.append(
                    ProbeAttempt(
                        profile_name=profile.name,
                        request_hex=tx_bytes.hex(" "),
                        response_hex=rx_bytes.hex(" "),
                        success=True,
                        parsed_summary=f"model={info.model}, fw={info.firmware_version}",
                    )
                )
            except Exception as exc:
                attempts.append(
                    ProbeAttempt(
                        profile_name=profile.name,
                        request_hex=tx_bytes.hex(" "),
                        response_hex=None,
                        success=False,
                        error=str(exc),
                    )
                )

        if capture_dir is not None:
            capture_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_path = capture_dir / f"cp1e_probe_{stamp}.json"
            payload = {
                "timestamp_utc": stamp,
                "attempts": [
                    {
                        **attempt.model_dump(),
                        "request_dump": format_hex_dump(bytes.fromhex(attempt.request_hex)),
                    }
                    for attempt in attempts
                ],
            }
            out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        return attempts
