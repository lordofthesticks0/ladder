"""Omron CP1E PLC driver over USB/FINS."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ladder.core.driver import PlcDriver, PlcProtocolError, PlcTransport
from ladder.core.ladder_ir import (
    ConnectionFieldSpec,
    DriverCapabilities,
    InstructionSpec,
    LadderCompileResult,
    LadderProgram,
    MemoryAreaSpec,
    OperandSpec,
)
from ladder.core.host_usb import query_host_usb_devices
from ladder.core.models import (
    DiscoveredDevice,
    PlcInfo,
    PlcMode,
    PlcStatus,
    ProbeAttempt,
    ReadResult,
    TransportType,
    WriteResult,
)
from ladder.core.registry import registry
from ladder.drivers.omron.fins import (
    FinsHeader,
    build_controller_data_read,
    build_controller_status_read,
    build_forced_set_reset,
    build_forced_set_reset_cancel,
    build_memory_area_read,
    build_memory_area_write,
    build_program_area_read,
    build_program_area_write,
    build_run,
    build_stop,
    decode_word_values,
    parse_controller_data_read,
    parse_controller_status_read,
    parse_fins_response,
    parse_program_area_read,
)
from ladder.drivers.omron.memory_map import CP1E_E20_AREAS, validate_cp1e_address
from ladder.drivers.omron.um import (
    UmProgramInfo,
    decode_cp1e_um,
    ladder_program_to_cp1e_words,
    patch_cp1e_um_program,
    um_to_ladder_program,
    verify_cp1e_um_checksums,
)
from ladder.drivers.omron.usb_framing import (
    DEFAULT_PROBE_PROFILES,
    OmronToolbusFraming,
    UsbFraming,
    build_extended_read_only_probe_plan,
    build_read_only_probe_plan,
    format_hex_dump,
)
from ladder.drivers.omron.usb_transport import (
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
        self.framing: UsbFraming = framing or OmronToolbusFraming(
            name="toolbus_p2_sum_all",
            length_offset=2,
            checksum_mode="sum16_be_all",
        )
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
        usb_desc = inspect_usb_device(OMRON_VID, OMRON_CP1E_PID)
        host_devices = query_host_usb_devices(vid=OMRON_VID, pid=OMRON_CP1E_PID)

        if usb_desc.accessible:
            host_meta = host_devices[0] if host_devices else None
            friendly = (
                usb_desc.product
                or (host_meta.name if host_meta else None)
                or "OMRON SYSMAC PLC Device"
            )
            identifier = (
                host_meta.identifier
                if host_meta
                else f"USB:{usb_desc.vendor_hex}:{usb_desc.product_hex}"
            )
            driver_svc = host_meta.driver_service if host_meta else "libusb"
            devices.append(
                DiscoveredDevice(
                    vendor=cls.vendor,
                    model_hint="CP1E / SYSMAC PLC",
                    driver_name=cls.name,
                    transport=TransportType.USB,
                    identifier=identifier,
                    friendly_name=friendly,
                    vid=usb_desc.vendor_id,
                    pid=usb_desc.product_id,
                    driver_service=driver_svc,
                    windows_status="OK" if host_meta and host_meta.platform == "win32" else None,
                    windows_error_code=host_meta.error_code if host_meta else None,
                    ready=True,
                    diagnostics=f"Accessible via libusb ({len(usb_desc.endpoints)} endpoints).",
                    notes=host_meta.notes if host_meta else [],
                )
            )
            return devices

        for host_dev in host_devices:
            devices.append(
                DiscoveredDevice(
                    vendor=cls.vendor,
                    model_hint="CP1E / SYSMAC PLC",
                    driver_name=cls.name,
                    transport=TransportType.USB,
                    identifier=host_dev.identifier,
                    friendly_name=host_dev.name,
                    vid=host_dev.vid,
                    pid=host_dev.pid,
                    driver_service=host_dev.driver_service,
                    windows_status="Error" if host_dev.error_code else None,
                    windows_error_code=host_dev.error_code,
                    ready=host_dev.ready,
                    diagnostics=host_dev.diagnostics,
                    notes=host_dev.notes,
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

    def read_program_raw(
        self,
        chunk_size: int = 256,
        max_bytes: int = 65536,
        program_number: int = 0xFFFF,
    ) -> bytes:
        """Read raw User Memory (UM) bytes from the CP1E via FINS 03 06."""
        buf = bytearray()
        offset = 0
        while offset < max_bytes:
            hdr = self._next_header()
            cmd = build_program_area_read(
                offset=offset,
                num_bytes=chunk_size,
                program_number=program_number,
                header=hdr,
            )
            wrapped = self.framing.wrap(cmd)
            raw_reply = self.transport.exchange(wrapped, timeout_ms=2000)
            unwrapped = self.framing.unwrap(raw_reply)
            chunk = parse_program_area_read(unwrapped, expected_sid=hdr.sid)
            if chunk.data:
                buf.extend(chunk.data)
            if chunk.is_last or not chunk.data:
                break
            offset += len(chunk.data)
        return bytes(buf)

    def read_ladder(self) -> UmProgramInfo:
        """Read and decode the current CP1E User Memory (UM) ladder program."""
        raw = self.read_program_raw()
        return decode_cp1e_um(raw)

    @classmethod
    def capabilities(cls) -> DriverCapabilities:
        areas = [
            MemoryAreaSpec(
                name=spec.canonical_name,
                data_type="word",
                writable=not spec.read_only,
                bit_addressable=spec.bit_addressable,
                min_address=spec.min_address,
                max_address=spec.max_address,
                description=spec.description,
            )
            for spec in CP1E_E20_AREAS.values()
        ]
        instructions = [
            InstructionSpec(
                mnemonic="LD",
                kind="contact",
                variant="default",
                label="NO Contact (LD)",
                description="Normally open CIO bit contact (0x8081).",
                operands=[OperandSpec(name="bit", kind="bit", example="CIO 0.00")],
            ),
            InstructionSpec(
                mnemonic="LD NOT",
                kind="contact",
                variant="negated",
                label="NC Contact (LD NOT)",
                description="Normally closed CIO bit contact (0x8085).",
                operands=[OperandSpec(name="bit", kind="bit", example="CIO 0.00")],
            ),
            InstructionSpec(
                mnemonic="OUT",
                kind="coil",
                variant="default",
                label="Output Coil (OUT)",
                description="Output CIO bit coil (0xC0C1).",
                operands=[OperandSpec(name="bit", kind="bit", example="CIO 100.00")],
            ),
        ]
        connection_fields = [
            ConnectionFieldSpec(
                name="vid",
                label="USB VID",
                field_type="text",
                default=f"0x{OMRON_VID:04X}",
                description="Omron USB Vendor ID",
            ),
            ConnectionFieldSpec(
                name="pid",
                label="USB PID",
                field_type="text",
                default=f"0x{OMRON_CP1E_PID:04X}",
                description="Omron CP1E USB Product ID",
            ),
        ]
        return DriverCapabilities(
            driver_name=cls.name,
            vendor=cls.vendor,
            display_name="Omron CP1E (USB / FINS)",
            supported_models=list(cls.supported_models),
            transports=["usb"],
            supports_ladder_read=True,
            supports_ladder_write=True,
            supports_memory_read=True,
            supports_memory_write=True,
            supports_bit_read=True,
            supports_bit_write=True,
            memory_areas=areas,
            instructions=instructions,
            connection_fields=connection_fields,
        )

    def read_ladder_ir(self) -> LadderProgram:
        """Read CP1E User Memory and return LadderProgram IR."""
        return um_to_ladder_program(self.read_ladder())

    def compile_ladder_ir(self, program: LadderProgram) -> LadderCompileResult:
        """Compile a LadderProgram IR into CP1E mnemonics and 32-bit UM instruction words."""
        try:
            mnemonics, words = ladder_program_to_cp1e_words(program)
        except PlcProtocolError as exc:
            return LadderCompileResult(
                driver=self.name,
                valid=False,
                errors=[str(exc)],
            )
        raw_insns = b"".join(w.to_bytes(4, "big") for w in words)
        return LadderCompileResult(
            driver=self.name,
            valid=True,
            mnemonics=mnemonics,
            code="\n".join(mnemonics),
            code_language="omron-cp1e-mnemonics",
            bytecode_hex=raw_insns.hex(" "),
            size_bytes=len(raw_insns),
            warnings=[
                "Live CP1E UM upload patches an existing UM container slot in-place and verifies checksums."
            ],
        )

    def write_ladder_ir(
        self,
        program: LadderProgram,
        *,
        dry_run: bool = False,
        resume_mode: PlcMode = PlcMode.RUN,
    ) -> dict[str, Any]:
        """Compile and patch CP1E User Memory with the given LadderProgram IR."""
        compiled = self.compile_ladder_ir(program)
        if not compiled.valid:
            raise PlcProtocolError("; ".join(compiled.errors))

        _, words = ladder_program_to_cp1e_words(program)
        if dry_run:
            return {
                "dry_run": True,
                "driver": self.name,
                "mnemonics": compiled.mnemonics,
                "size_bytes": compiled.size_bytes,
                "bytecode_hex": compiled.bytecode_hex,
            }

        base_um = self.read_program_raw()
        patched = patch_cp1e_um_program(base_um, words)
        self.write_program_raw(patched, verify=True, resume_mode=resume_mode)
        status = self.get_status()
        return {
            "dry_run": False,
            "driver": self.name,
            "mnemonics": compiled.mnemonics,
            "size_bytes": len(patched),
            "status": status.model_dump(mode="json"),
        }

    def stop(self) -> PlcStatus:
        """Switch the PLC CPU to PROGRAM mode (FINS 04 02)."""
        hdr = self._next_header()
        cmd = build_stop(header=hdr)
        self._fins_exchange(cmd, 0x04, 0x02, hdr.sid)
        return self.get_status()

    def run(self, mode: PlcMode = PlcMode.RUN, retry_busy: int = 8) -> PlcStatus:
        """Switch the PLC CPU to RUN or MONITOR mode (FINS 04 01), retrying on 0x2605 busy."""
        for attempt in range(retry_busy + 1):
            hdr = self._next_header()
            cmd = build_run(mode=mode, header=hdr)
            try:
                self._fins_exchange(cmd, 0x04, 0x01, hdr.sid)
                return self.get_status()
            except PlcProtocolError as exc:
                if "Service already executing" in str(exc) and attempt < retry_busy:
                    time.sleep(0.25)
                    continue
                raise
        return self.get_status()

    def force_bit(self, area: str, word: int, bit: int, spec: int) -> None:
        """Issue FINS 23 01 Forced Set/Reset (0x0001=ON, 0x0000=OFF, 0x8000=Cancel)."""
        _, area_code = validate_cp1e_address(area, word, count=1, bit=bit, is_bit=True)
        hdr = self._next_header()
        cmd = build_forced_set_reset(area_code, word, bit, spec=spec, header=hdr)
        self._fins_exchange(cmd, 0x23, 0x01, hdr.sid)

    def cancel_forces(self) -> None:
        """Cancel all forced bits on the PLC (FINS 23 02)."""
        hdr = self._next_header()
        cmd = build_forced_set_reset_cancel(header=hdr)
        self._fins_exchange(cmd, 0x23, 0x02, hdr.sid)

    def backup_um(self, out_path: Path) -> dict[str, object]:
        """Back up CP1E User Memory (.bin) and verified metadata sidecar (.json)."""
        raw = self.read_program_raw()
        if not verify_cp1e_um_checksums(raw):
            raise PlcProtocolError("UM backup failed checksum/magic validation.")
        info = self.get_info()
        prog = decode_cp1e_um(raw)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)

        sha256 = hashlib.sha256(raw).hexdigest()
        sidecar_path = out_path.with_suffix(".json")
        metadata: dict[str, object] = {
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "backup_file": str(out_path),
            "sha256": sha256,
            "size_bytes": len(raw),
            "model": info.model,
            "firmware_version": info.firmware_version,
            "program": prog.model_dump(mode="json"),
        }
        sidecar_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return metadata

    def write_program_raw(
        self,
        data: bytes,
        chunk_size: int = 256,
        verify: bool = True,
        resume_mode: PlcMode | None = None,
        program_number: int = 0xFFFF,
    ) -> None:
        """Write raw User Memory (UM) bytes to the CP1E via FINS 03 07."""
        if len(data) < 304 or len(data) % 4 != 0:
            raise PlcProtocolError(
                f"Invalid UM image size ({len(data)} bytes; must be >= 304 and multiple of 4)."
            )
        if not verify_cp1e_um_checksums(data):
            raise PlcProtocolError("Refusing to write UM image with invalid magic or checksum.")

        status = self.stop()
        if status.mode != PlcMode.PROGRAM:
            raise PlcProtocolError(
                f"Expected PROGRAM mode before 03 07 write, got {status.mode.value}."
            )

        for offset in range(0, len(data), chunk_size):
            chunk = data[offset : offset + chunk_size]
            is_last = offset + chunk_size >= len(data)
            hdr = self._next_header()
            cmd = build_program_area_write(
                offset=offset,
                data=chunk,
                is_last=is_last,
                program_number=program_number,
                header=hdr,
            )
            self._fins_exchange(cmd, 0x03, 0x07, hdr.sid)

        if verify:
            readback = self.read_program_raw(chunk_size=chunk_size, program_number=program_number)
            if readback != data:
                raise PlcProtocolError(
                    f"UM readback verification failed (wrote {len(data)} B, read {len(readback)} B)."
                )

        if resume_mode is not None:
            self.run(mode=resume_mode)

    def restore_um(self, backup_path: Path, resume_mode: PlcMode = PlcMode.RUN) -> PlcStatus:
        """Restore a backed-up UM image (.bin), verifying sidecar SHA-256 if present."""
        if not backup_path.exists():
            raise PlcProtocolError(f"Backup file not found: {backup_path}")
        data = backup_path.read_bytes()
        sidecar = backup_path.with_suffix(".json")
        if sidecar.exists():
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
            expected_sha = meta.get("sha256")
            actual_sha = hashlib.sha256(data).hexdigest()
            if expected_sha and expected_sha != actual_sha:
                raise PlcProtocolError(
                    f"Backup SHA-256 mismatch: expected {expected_sha}, got {actual_sha}."
                )
        self.write_program_raw(data, verify=True, resume_mode=resume_mode)
        return self.get_status()

    def probe_framing(
        self,
        profiles: tuple[UsbFraming, ...] | None = None,
        capture_dir: Path | None = None,
        timeout_ms: int = 300,
        extended: bool = True,
        stop_on_reply: bool = True,
    ) -> list[ProbeAttempt]:
        """Run read-only probes across candidate USB framing profiles."""
        if hasattr(self.transport, "drain_in"):
            self.transport.drain_in(timeout_ms=50)

        if profiles is not None:
            hdr = self._next_header()
            plan: list[tuple[str, UsbFraming | None, bytes]] = [
                (p.name, p, tx) for p, tx in build_read_only_probe_plan(profiles=profiles, header=hdr)
            ]
        elif extended:
            plan = build_extended_read_only_probe_plan(sid_start=(self._sid + 1) & 0xFF)
            self._sid = (self._sid + len(plan) + 1) & 0xFF
        else:
            hdr = self._next_header()
            plan = [
                (p.name, p, tx)
                for p, tx in build_read_only_probe_plan(profiles=DEFAULT_PROBE_PROFILES, header=hdr)
            ]

        attempts: list[ProbeAttempt] = []

        for label, profile, tx_bytes in plan:
            rx_bytes: bytes | None = None
            try:
                rx_bytes = self.transport.exchange(tx_bytes, timeout_ms=timeout_ms)
                if profile is None:
                    attempts.append(
                        ProbeAttempt(
                            profile_name=label,
                            request_hex=tx_bytes.hex(" "),
                            response_hex=rx_bytes.hex(" "),
                            success=bool(rx_bytes),
                            parsed_summary=f"raw_reply ({len(rx_bytes)} bytes)",
                        )
                    )
                else:
                    unwrapped = profile.unwrap(rx_bytes)
                    if label.startswith("hostlink_ms") or label.startswith("hostlink_mm"):
                        summary = unwrapped.decode("ascii", errors="replace")
                        attempts.append(
                            ProbeAttempt(
                                profile_name=label,
                                request_hex=tx_bytes.hex(" "),
                                response_hex=rx_bytes.hex(" "),
                                success=True,
                                parsed_summary=summary,
                            )
                        )
                    else:
                        if label.startswith("hostlink_fa"):
                            attempts.append(
                                ProbeAttempt(
                                    profile_name=label,
                                    request_hex=tx_bytes.hex(" "),
                                    response_hex=rx_bytes.hex(" "),
                                    success=True,
                                    parsed_summary=unwrapped.decode("ascii", errors="replace"),
                                )
                            )
                        else:
                            resp = parse_fins_response(unwrapped)
                            if (resp.mrc, resp.src) == (0x05, 0x01):
                                info = parse_controller_data_read(resp, transport=self.transport_type)
                                summary = f"model={info.model}, fw={info.firmware_version}"
                            elif (resp.mrc, resp.src) == (0x06, 0x01):
                                status = parse_controller_status_read(resp)
                                summary = f"mode={status.mode.value}"
                            else:
                                summary = f"mrc=0x{resp.mrc:02X}, src=0x{resp.src:02X}, data={resp.data.hex(' ')}"
                            attempts.append(
                                ProbeAttempt(
                                    profile_name=label,
                                    request_hex=tx_bytes.hex(" "),
                                    response_hex=rx_bytes.hex(" "),
                                    success=True,
                                    parsed_summary=summary,
                                )
                            )
            except Exception as exc:
                attempts.append(
                    ProbeAttempt(
                        profile_name=label,
                        request_hex=tx_bytes.hex(" "),
                        response_hex=rx_bytes.hex(" ") if rx_bytes is not None else None,
                        success=False,
                        error=str(exc),
                    )
                )

            if stop_on_reply and rx_bytes:
                break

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
                        "response_dump": (
                            format_hex_dump(bytes.fromhex(attempt.response_hex))
                            if attempt.response_hex
                            else None
                        ),
                    }
                    for attempt in attempts
                ],
            }
            out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        return attempts
