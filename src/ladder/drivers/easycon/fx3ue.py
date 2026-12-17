"""Easycon FX3UE Ethernet PLC driver (TCP 5556)."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import struct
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
from ladder.core.models import (
    DiscoveredDevice,
    MemoryDataType,
    PlcInfo,
    PlcStatus,
    ProbeAttempt,
    ReadResult,
    TransportType,
    WriteResult,
)
from ladder.core.registry import registry
from ladder.drivers.easycon.memory_map import (
    FX3U_AREAS,
    compute_e00_bit_address,
    compute_e00_word_address,
    parse_device_address,
    resolve_fx3u_area,
)
from ladder.drivers.easycon.program import (
    LADDER_BASE_ADDR,
    PARAM_BASE_ADDR,
    PARAM_SIZE_BYTES,
    Fx3uProgramInfo,
    decode_fx3u_program,
    encode_fx3u_program,
    fx3u_to_ladder_program,
    ladder_program_to_fx3u_mnemonics,
    trim_fx3u_ladder_bytes,
)
from ladder.drivers.easycon.protocol import (
    FX_ENQ,
    FX_PROGRAM_WRITE_MODE_ADDR,
    FX_REMOTE_RUN_ENABLE_ADDR,
    FX_REMOTE_RUN_EXEC_ADDR,
    FX_REMOTE_STOP_ADDR,
    build_device_read,
    build_device_write,
    build_enq,
    build_force_off,
    build_force_on,
    build_online_write_end,
    build_program_commit,
    build_program_erase,
    build_program_read,
    build_program_write,
    decode_dwords_le,
    decode_enet_socket_table,
    decode_plc_info,
    decode_plc_status,
    decode_words_le,
    format_hex_dump,
    parse_fx_response,
)
from ladder.drivers.easycon.transport import (
    DEFAULT_EASYCON_HOST,
    DEFAULT_EASYCON_PORT,
    EasyconTcpTransport,
)


def _candidate_hosts_from_env_or_arp() -> list[str]:
    """Collect candidate IPv4 hosts from `LADDER_EASYCON_HOSTS` or Linux `/proc/net/arp`."""
    env_hosts = os.environ.get("LADDER_EASYCON_HOSTS")
    if env_hosts is not None:
        return [item.strip() for item in env_hosts.split(",") if item.strip()]

    arp_path = Path("/proc/net/arp")
    if not arp_path.exists():
        return []

    candidates: list[str] = []
    try:
        lines = arp_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []

    for line in lines[1:]:
        parts = line.split()
        if len(parts) >= 4:
            ip, _, flags = parts[0], parts[1], parts[2]
            if flags != "0x0" and ip != "0.0.0.0" and ip not in candidates:
                candidates.append(ip)
    return candidates


def _quick_enq_probe(host: str, port: int = DEFAULT_EASYCON_PORT, timeout_s: float = 0.15) -> bool:
    """Send a strictly read-only 1-byte ENQ (`0x05`) and check for ACK (`0x06`)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    try:
        sock.connect((host, port))
        sock.sendall(bytes((FX_ENQ,)))
        reply = sock.recv(16)
        return reply == b"\x06"
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


@registry.register
class EasyconFX3UEDriver(PlcDriver):
    """Driver for Easycon FX3UE series Ethernet PLCs over TCP 5556."""

    name = "easycon_fx3ue"
    vendor = "Easycon"
    supported_models = ("FX3UE", "FX3U", "FX3U-ENET")

    def __init__(
        self,
        host: str = DEFAULT_EASYCON_HOST,
        port: int = DEFAULT_EASYCON_PORT,
        transport: PlcTransport | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.transport: PlcTransport = transport or EasyconTcpTransport(host=host, port=port)

    @classmethod
    def discover(cls) -> list[DiscoveredDevice]:
        devices: list[DiscoveredDevice] = []
        for ip in _candidate_hosts_from_env_or_arp():
            if _quick_enq_probe(ip, DEFAULT_EASYCON_PORT):
                devices.append(
                    DiscoveredDevice(
                        vendor=cls.vendor,
                        model_hint="FX3UE / FX3U Ethernet PLC",
                        driver_name=cls.name,
                        transport=TransportType.ETHERNET_TCP,
                        identifier=f"tcp://{ip}:{DEFAULT_EASYCON_PORT}",
                        friendly_name=f"Easycon FX3UE ({ip}:{DEFAULT_EASYCON_PORT})",
                        driver_service="tcp",
                        ready=True,
                        diagnostics=f"Responded 0x06 (ACK) to read-only ENQ on {ip}:{DEFAULT_EASYCON_PORT}.",
                    )
                )
        return devices

    def connect(self) -> None:
        self.transport.open()

    def disconnect(self) -> None:
        self.transport.close()

    def raw_exchange(self, payload: bytes, timeout_ms: int = 2000) -> bytes:
        return self.transport.exchange(payload, timeout_ms=timeout_ms)

    def ping_enq(self, timeout_ms: int = 1000) -> bool:
        """Send 1-byte ENQ (`0x05`) and return True if PLC responds `0x06` (ACK)."""
        rx = self.transport.exchange(build_enq(), timeout_ms=timeout_ms)
        return rx == b"\x06"

    def _e00_read(self, address: int, num_bytes: int, chunk_size: int = 128) -> bytes:
        if num_bytes < 1:
            raise PlcProtocolError(f"E00 read length must be >= 1, got {num_bytes}.")
        step = max(1, min(chunk_size, 255))
        buf = bytearray()
        offset = 0
        while offset < num_bytes:
            n = min(step, num_bytes - offset)
            frame = build_device_read(address + offset, n)
            rx = self.transport.exchange(frame, timeout_ms=2000)
            buf.extend(parse_fx_response(rx))
            offset += n
        return bytes(buf)

    def _e01_read(self, address: int, num_bytes: int, chunk_size: int = 128) -> bytes:
        if num_bytes < 1:
            raise PlcProtocolError(f"E01 read length must be >= 1, got {num_bytes}.")
        if address < LADDER_BASE_ADDR and address + num_bytes > LADDER_BASE_ADDR:
            raise PlcProtocolError(
                "E01 read must not cross the 0x805C parameter/program boundary."
            )
        step = max(1, min(chunk_size, 255))
        buf = bytearray()
        offset = 0
        while offset < num_bytes:
            n = min(step, num_bytes - offset)
            frame = build_program_read(address + offset, n)
            rx = self.transport.exchange(frame, timeout_ms=2000)
            buf.extend(parse_fx_response(rx))
            offset += n
        return bytes(buf)

    def get_info(self) -> PlcInfo:
        raw = self._e00_read(0x8000, 1024, chunk_size=128)
        words = decode_words_le(raw, 512)
        return decode_plc_info(
            words,
            transport=TransportType.ETHERNET_TCP,
            raw_hex=raw[:64].hex(" "),
        )

    def get_status(self) -> PlcStatus:
        d_raw = self._e00_read(0x8000, 1024, chunk_size=128)
        m_raw = self._e00_read(0x8C00, 64, chunk_size=64)
        words = decode_words_le(d_raw, 512)
        return decode_plc_status(words, m_raw)

    def read_memory(self, area: str, address: int, count: int = 1) -> ReadResult:
        spec, byte_addr, num_bytes = compute_e00_word_address(
            area, address, count=count, for_write=False
        )
        raw = self._e00_read(byte_addr, num_bytes, chunk_size=128)
        if spec.data_type == MemoryDataType.DWORD:
            values = decode_dwords_le(raw, count)
            hex_values = [f"0x{v:08X}" for v in values]
        else:
            values = decode_words_le(raw, count)
            hex_values = [f"0x{v:04X}" for v in values]
        return ReadResult(
            area=spec.canonical_name,
            address=address,
            count=count,
            values=values,
            hex_values=hex_values,
            raw_response_hex=raw.hex(" "),
        )

    def write_memory(
        self,
        area: str,
        address: int,
        values: list[int],
        dry_run: bool = False,
    ) -> WriteResult:
        if not values:
            raise PlcProtocolError("Write values must not be empty.")
        spec, byte_addr, _ = compute_e00_word_address(
            area, address, count=len(values), for_write=True
        )
        payload = bytearray()
        if spec.data_type == MemoryDataType.DWORD:
            for val in values:
                if val < 0 or val > 0xFFFFFFFF:
                    raise PlcProtocolError(
                        f"Dword value {val} out of 32-bit unsigned range [0..0xFFFFFFFF]."
                    )
                payload.extend(struct.pack("<I", val))
        else:
            for val in values:
                if val < 0 or val > 0xFFFF:
                    raise PlcProtocolError(
                        f"Word value {val} out of 16-bit unsigned range [0..65535]."
                    )
                payload.extend(struct.pack("<H", val))

        chunk_limit = 252 if spec.data_type == MemoryDataType.DWORD else 254
        frames: list[bytes] = []
        raw_bytes = bytes(payload)
        for off in range(0, len(raw_bytes), chunk_limit):
            chunk = raw_bytes[off : off + chunk_limit]
            frames.append(build_device_write(byte_addr + off, chunk))

        if dry_run:
            return WriteResult(
                area=spec.canonical_name,
                address=address,
                values=values,
                dry_run=True,
                acknowledged=False,
                raw_response_hex=" | ".join(f.hex(" ") for f in frames),
            )

        replies: list[bytes] = []
        for frame in frames:
            rx = self.transport.exchange(frame, timeout_ms=2000)
            parse_fx_response(rx)
            replies.append(rx)

        return WriteResult(
            area=spec.canonical_name,
            address=address,
            values=values,
            dry_run=False,
            acknowledged=True,
            raw_response_hex=" | ".join(r.hex(" ") for r in replies),
        )

    def read_bit(self, area: str, word: int, bit: int) -> bool:
        if bit < 0 or bit > 15:
            raise PlcProtocolError(f"Bit offset must be in 0..15, got {bit}.")
        if word < 0:
            raise PlcProtocolError(f"Word index must be >= 0, got {word}.")
        spec = resolve_fx3u_area(area)
        bit_index = (8000 + word * 16 + bit) if spec.canonical_name == "SM" else (word * 16 + bit)
        _, byte_addr, bit_in_byte = compute_e00_bit_address(
            spec.canonical_name, bit_index, for_write=False
        )
        raw = self._e00_read(byte_addr, 1, chunk_size=1)
        return bool(raw[0] & (1 << bit_in_byte))

    def write_bit(
        self,
        area: str,
        word: int,
        bit: int,
        value: bool,
        dry_run: bool = False,
    ) -> WriteResult:
        if bit < 0 or bit > 15:
            raise PlcProtocolError(f"Bit offset must be in 0..15, got {bit}.")
        if word < 0:
            raise PlcProtocolError(f"Word index must be >= 0, got {word}.")
        spec = resolve_fx3u_area(area)
        bit_index = (8000 + word * 16 + bit) if spec.canonical_name == "SM" else (word * 16 + bit)
        target_spec, byte_addr, bit_in_byte = compute_e00_bit_address(
            spec.canonical_name, bit_index, for_write=True
        )

        if dry_run:
            preview_byte = (1 << bit_in_byte) if value else 0
            frame = build_device_write(byte_addr, bytes((preview_byte,)))
            return WriteResult(
                area=target_spec.canonical_name,
                address=word,
                bit=bit,
                values=[1 if value else 0],
                dry_run=True,
                acknowledged=False,
                raw_response_hex=frame.hex(" "),
            )

        current = self._e00_read(byte_addr, 1, chunk_size=1)[0]
        if value:
            updated = current | (1 << bit_in_byte)
        else:
            updated = current & ~(1 << bit_in_byte)
        frame = build_device_write(byte_addr, bytes((updated,)))
        rx = self.transport.exchange(frame, timeout_ms=2000)
        parse_fx_response(rx)
        return WriteResult(
            area=target_spec.canonical_name,
            address=word,
            bit=bit,
            values=[1 if value else 0],
            dry_run=False,
            acknowledged=True,
            raw_response_hex=rx.hex(" "),
        )

    def read_coil(self, device: str) -> bool:
        """Read a single FX3U bit device by name (e.g., `'X004'`, `'Y001'`, `'M10'`, `'M8000'`)."""
        area, bit_index = parse_device_address(device)
        _, byte_addr, bit_in_byte = compute_e00_bit_address(area, bit_index, for_write=False)
        raw = self._e00_read(byte_addr, 1, chunk_size=1)
        return bool(raw[0] & (1 << bit_in_byte))

    def read_float(self, address: int) -> float:
        """Read a 32-bit IEEE-754 little-endian float from consecutive `D` registers (`D[n..n+1]`)."""
        spec, byte_addr, num_bytes = compute_e00_word_address("D", address, count=2, for_write=False)
        if spec.canonical_name != "D":
            raise PlcProtocolError("read_float targets D0..D7999 registers.")
        raw = self._e00_read(byte_addr, num_bytes, chunk_size=4)
        return struct.unpack("<f", raw)[0]

    def read_parameters_raw(self) -> bytes:
        """Read the 92-byte (`0x5C`) FX3U parameter header at `E01 0x8000..0x805B`."""
        return self._e01_read(PARAM_BASE_ADDR, PARAM_SIZE_BYTES, chunk_size=128)

    def read_enet_config_raw(self) -> bytes:
        """Read the 192-byte `E01 0x8000` block exposing the W5500 config table at `+0x60..+0xBF`."""
        frame = build_program_read(PARAM_BASE_ADDR, 0xC0)
        rx = self.transport.exchange(frame, timeout_ms=2000)
        return parse_fx_response(rx)

    def read_program_raw(self, chunk_size: int = 128, max_bytes: int = 65536) -> bytes:
        """Read compiled FX3U ladder bytecode starting strictly at `E01 0x805C`."""
        step = max(2, min(chunk_size, 254))
        if step % 2 == 1:
            step -= 1

        buf = bytearray()
        offset = 0
        while offset < max_bytes and (LADDER_BASE_ADDR + offset) <= 0xFFFF:
            addr = LADDER_BASE_ADDR + offset
            n = min(step, 0x10000 - addr)
            chunk = self._e01_read(addr, n, chunk_size=step)
            buf.extend(chunk)
            if b"\x0f\x00\xff\xff" in buf:
                break
            if len(buf) >= 256 and all(b == 0xFF for b in chunk):
                break
            offset += len(chunk)

        return trim_fx3u_ladder_bytes(bytes(buf))

    def read_ladder(self) -> Fx3uProgramInfo:
        """Read and decode the live Easycon FX3UE parameter block and ladder program."""
        param_bytes = self.read_parameters_raw()
        ladder_bytes = self.read_program_raw()
        return decode_fx3u_program(ladder_bytes, param_bytes=param_bytes)

    @classmethod
    def capabilities(cls) -> DriverCapabilities:
        areas = [
            MemoryAreaSpec(
                name=spec.canonical_name,
                data_type=spec.data_type.value,  # type: ignore[arg-type]
                writable=not spec.read_only,
                bit_addressable=(spec.data_type == MemoryDataType.BIT),
                min_address=spec.min_address,
                max_address=spec.max_address,
                description=spec.description,
            )
            for spec in FX3U_AREAS.values()
        ]
        instructions = [
            InstructionSpec(
                mnemonic="LD",
                kind="contact",
                variant="default",
                label="NO Contact (LD/AND/OR)",
                description="Normally open bit contact (X, Y, M, S, T, C).",
                operands=[OperandSpec(name="device", kind="bit", example="X000")],
            ),
            InstructionSpec(
                mnemonic="LDI",
                kind="contact",
                variant="negated",
                label="NC Contact (LDI/ANI/ORI)",
                description="Normally closed bit contact.",
                operands=[OperandSpec(name="device", kind="bit", example="X001")],
            ),
            InstructionSpec(
                mnemonic="LDP",
                kind="contact",
                variant="risingEdge",
                label="Rising Edge (LDP/ANDP/ORP)",
                description="Positive-edge pulse contact.",
                operands=[OperandSpec(name="device", kind="bit", example="M10")],
            ),
            InstructionSpec(
                mnemonic="LDF",
                kind="contact",
                variant="fallingEdge",
                label="Falling Edge (LDF/ANDF/ORF)",
                description="Negative-edge pulse contact.",
                operands=[OperandSpec(name="device", kind="bit", example="M10")],
            ),
            InstructionSpec(
                mnemonic="OUT",
                kind="coil",
                variant="default",
                label="Output Coil (OUT)",
                description="Standard output coil (Y, M, S).",
                operands=[OperandSpec(name="device", kind="bit", example="Y000")],
            ),
            InstructionSpec(
                mnemonic="SET",
                kind="coil",
                variant="set",
                label="Latch Coil (SET)",
                description="Latch bit ON.",
                operands=[OperandSpec(name="device", kind="bit", example="M100")],
            ),
            InstructionSpec(
                mnemonic="RST",
                kind="coil",
                variant="reset",
                label="Reset Coil (RST)",
                description="Reset bit/timer/counter OFF.",
                operands=[OperandSpec(name="device", kind="bit", example="M100")],
            ),
            InstructionSpec(
                mnemonic="OUT",
                kind="block",
                label="Timer (OUT T)",
                description="100ms/10ms timer coil (e.g. T20 K100).",
                operands=[
                    OperandSpec(name="timer", kind="timer", example="T20"),
                    OperandSpec(name="preset", kind="const", example="K100"),
                ],
            ),
            InstructionSpec(
                mnemonic="OUT",
                kind="block",
                label="Counter (OUT C)",
                description="16/32-bit counter coil (e.g. C0 K10).",
                operands=[
                    OperandSpec(name="counter", kind="counter", example="C0"),
                    OperandSpec(name="preset", kind="const", example="K10"),
                ],
            ),
            InstructionSpec(
                mnemonic="MOV",
                kind="block",
                label="Move Word (MOV)",
                description="Copy 16-bit source to destination register.",
                operands=[
                    OperandSpec(name="src", kind="any", example="K10"),
                    OperandSpec(name="dst", kind="word", example="D100"),
                ],
            ),
            InstructionSpec(
                mnemonic="ADD",
                kind="block",
                label="Add 16-bit (ADD)",
                description="dst = s1 + s2",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K1"),
                    OperandSpec(name="dst", kind="word", example="D102"),
                ],
            ),
            InstructionSpec(
                mnemonic="SUB",
                kind="block",
                label="Sub 16-bit (SUB)",
                description="dst = s1 - s2",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K1"),
                    OperandSpec(name="dst", kind="word", example="D102"),
                ],
            ),
            InstructionSpec(
                mnemonic="MUL",
                kind="block",
                label="Multiply 16-bit (MUL)",
                description="dst[32-bit] = s1 * s2",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K2"),
                    OperandSpec(name="dst", kind="word", example="D102"),
                ],
            ),
            InstructionSpec(
                mnemonic="DIV",
                kind="block",
                label="Divide 16-bit (DIV)",
                description="dst = s1 / s2, dst+1 = remainder",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K2"),
                    OperandSpec(name="dst", kind="word", example="D102"),
                ],
            ),
            InstructionSpec(
                mnemonic="CMP",
                kind="block",
                label="Compare (CMP)",
                description="Compare s1 vs s2 and set bit flags dst..dst+2.",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K50"),
                    OperandSpec(name="dst", kind="bit", example="M10"),
                ],
            ),
            InstructionSpec(
                mnemonic="LD=",
                kind="block",
                label="Inline Compare (=)",
                description="Active when s1 == s2.",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K1"),
                ],
            ),
            InstructionSpec(
                mnemonic="LD>",
                kind="block",
                label="Inline Compare (>)",
                description="Active when s1 > s2.",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K1"),
                ],
            ),
            InstructionSpec(
                mnemonic="LD<",
                kind="block",
                label="Inline Compare (<)",
                description="Active when s1 < s2.",
                operands=[
                    OperandSpec(name="s1", kind="any", example="D100"),
                    OperandSpec(name="s2", kind="any", example="K10"),
                ],
            ),
        ]
        connection_fields = [
            ConnectionFieldSpec(
                name="host",
                label="PLC IP / Host",
                field_type="text",
                default=DEFAULT_EASYCON_HOST,
                description="Easycon FX3UE IPv4 address",
            ),
            ConnectionFieldSpec(
                name="port",
                label="TCP Port",
                field_type="number",
                default=DEFAULT_EASYCON_PORT,
                description="MELSOFT Ethernet TCP port (default 5556)",
            ),
        ]
        return DriverCapabilities(
            driver_name=cls.name,
            vendor=cls.vendor,
            display_name="Easycon FX3UE (TCP 5556)",
            supported_models=list(cls.supported_models),
            transports=["ethernet_tcp"],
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
        """Read FX3UE ladder bytecode and return LadderProgram IR."""
        return fx3u_to_ladder_program(self.read_ladder())

    def compile_ladder_ir(self, program: LadderProgram) -> LadderCompileResult:
        """Compile a LadderProgram IR into FX3U mnemonics and LE bytecode."""
        try:
            mnemonics = ladder_program_to_fx3u_mnemonics(program)
            bytecode = encode_fx3u_program(mnemonics, append_end=True)
            decoded = decode_fx3u_program(bytecode)
            if decoded.unknown_count > 0:
                raise PlcProtocolError(
                    f"Compiled FX3U bytecode contains {decoded.unknown_count} unknown tokens."
                )
        except PlcProtocolError as exc:
            return LadderCompileResult(
                driver=self.name,
                valid=False,
                errors=[str(exc)],
            )
        return LadderCompileResult(
            driver=self.name,
            valid=True,
            mnemonics=mnemonics,
            code="\n".join(mnemonics),
            code_language="fx3u-mnemonics",
            bytecode_hex=bytecode.hex(" "),
            size_bytes=len(bytecode),
        )

    def write_ladder_ir(
        self,
        program: LadderProgram,
        *,
        dry_run: bool = False,
        resume_run: bool = True,
    ) -> dict[str, Any]:
        """Compile LadderProgram IR and upload it to the Easycon FX3UE PLC."""
        mnemonics = ladder_program_to_fx3u_mnemonics(program)
        return self.upload_ladder(mnemonics, resume_run=resume_run, dry_run=dry_run)

    def backup_program(self, out_path: Path) -> dict[str, object]:
        """Back up raw FX3UE ladder bytecode (`.bin`) and full decoded metadata sidecar (`.json`)."""
        info = self.get_info()
        status = self.get_status()
        param_bytes = self.read_parameters_raw()
        enet_overread = self.read_enet_config_raw()
        enet_config = decode_enet_socket_table(enet_overread)
        ladder_bytes = self.read_program_raw()
        program = decode_fx3u_program(ladder_bytes, param_bytes=param_bytes)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(ladder_bytes)

        sha256 = hashlib.sha256(ladder_bytes).hexdigest()
        sidecar_path = out_path.with_suffix(".json")
        metadata: dict[str, object] = {
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "host": self.host,
            "port": self.port,
            "backup_file": str(out_path),
            "sha256": sha256,
            "ladder_start_address": f"0x{LADDER_BASE_ADDR:04X}",
            "size_bytes": len(ladder_bytes),
            "param_bytes_hex": param_bytes.hex(" "),
            "enet_config": enet_config,
            "info": info.model_dump(mode="json"),
            "status": status.model_dump(mode="json"),
            "program": program.model_dump(mode="json"),
        }
        sidecar_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return metadata

    def _expect_ack(self, frame: bytes, label: str, timeout_ms: int = 3000) -> bytes:
        rx = self.transport.exchange(frame, timeout_ms=timeout_ms)
        if rx != b"\x06":
            raise PlcProtocolError(
                f"Expected ACK (0x06) for {label}, got {rx.hex(' ') or '<empty>'}."
            )
        return rx

    def force_coil(self, device: str, value: bool, dry_run: bool = False) -> WriteResult:
        """Force a single FX3U bit device ON (`E7`) or OFF (`E8`) by name (e.g. `'M1534'`, `'Y001'`)."""
        area, bit_index = parse_device_address(device)
        target_spec, byte_addr, bit_in_byte = compute_e00_bit_address(
            area, bit_index, for_write=True
        )
        if byte_addr < 0x8000:
            raise PlcProtocolError(
                f"Area {target_spec.canonical_name} (E00 0x{byte_addr:04X}) does not support E7/E8 force."
            )
        force_addr = (byte_addr - 0x8000) * 8 + bit_in_byte
        frame = build_force_on(force_addr) if value else build_force_off(force_addr)
        if dry_run:
            return WriteResult(
                area=target_spec.canonical_name,
                address=bit_index,
                bit=bit_in_byte,
                values=[1 if value else 0],
                dry_run=True,
                acknowledged=False,
                raw_response_hex=frame.hex(" "),
            )
        rx = self._expect_ack(frame, f"force {'ON' if value else 'OFF'} {device}")
        return WriteResult(
            area=target_spec.canonical_name,
            address=bit_index,
            bit=bit_in_byte,
            values=[1 if value else 0],
            dry_run=False,
            acknowledged=True,
            raw_response_hex=rx.hex(" "),
        )

    def stop(self) -> PlcStatus:
        """Switch the Easycon FX3UE CPU to STOP mode via Remote STOP (`E7 2560`, Force ON `M8037`)."""
        self._expect_ack(build_force_on(FX_REMOTE_STOP_ADDR), "remote STOP (M8037 ON)")
        time.sleep(0.1)
        return self.get_status()

    def run(self) -> PlcStatus:
        """Switch the Easycon FX3UE CPU to RUN mode (`M8037 OFF` + `M8035 ON` + `M8036 ON`)."""
        self._expect_ack(build_force_off(FX_REMOTE_STOP_ADDR), "clear remote STOP (M8037 OFF)")
        self._expect_ack(build_force_on(FX_REMOTE_RUN_ENABLE_ADDR), "enable forced RUN (M8035 ON)")
        self._expect_ack(build_force_on(FX_REMOTE_RUN_EXEC_ADDR), "execute forced RUN (M8036 ON)")
        time.sleep(0.2)
        return self.get_status()

    def write_program_raw(
        self,
        ladder_bytes: bytes,
        *,
        resume_run: bool = True,
        chunk_size: int = 254,
        dry_run: bool = False,
        verify_readback: bool = True,
    ) -> PlcStatus:
        """Upload compiled FX3U ladder bytecode using the live-verified GX Works2 sequence.

        Sequence:
        1. Remote STOP (`E7 2560`)
        2. Enter Program Write Mode (`E7 7660`, `M8118 ON`)
        3. Erase 32k-step program area (`F71805C1FD5C0FF`)
        4. Write `E11` in 254-byte (`0xFE`) chunks from `0x805C` (final chunk `0xFF`-padded)
        5. Exit Program Write Mode (`E8 7660`, `M8118 OFF`)
        6. Commit / checksum recalc (`B`) + End online write (`EEA2001FFFF`)
        7. Optional Remote RUN (`E8 2560` + `E7 2360` + `E7 2460`) and status/readback check
        """
        if not ladder_bytes or len(ladder_bytes) % 2 != 0:
            raise PlcProtocolError(
                f"FX3U ladder bytecode must be non-empty and 16-bit word-aligned, got {len(ladder_bytes)} bytes."
            )
        if not ladder_bytes.endswith(b"\x0f\x00"):
            raise PlcProtocolError(
                "FX3U ladder bytecode must end with END instruction (0x000F / little-endian 0f 00)."
            )
        if LADDER_BASE_ADDR + len(ladder_bytes) > 0xFFFF:
            raise PlcProtocolError(
                f"Ladder bytecode ({len(ladder_bytes)} B) exceeds E11 16-bit address space."
            )

        step = max(2, min(chunk_size, 254))
        if step % 2 == 1:
            step -= 1
        padded_len = ((len(ladder_bytes) + step - 1) // step) * step
        padded = ladder_bytes + b"\xff" * (padded_len - len(ladder_bytes))

        if dry_run:
            return PlcStatus(
                mode=self.get_status().mode if False else decode_plc_status([0] * 512, b"\x00" * 64).mode,
                fatal_error=False,
                non_fatal_error=False,
                message=(
                    f"Dry-run: would upload {len(ladder_bytes)} bytes ({len(ladder_bytes) // 2} steps) "
                    f"in {len(padded) // step} E11 chunks ({step} B each) starting at 0x{LADDER_BASE_ADDR:04X}."
                ),
            )

        # 1. Remote STOP
        self._expect_ack(build_force_on(FX_REMOTE_STOP_ADDR), "remote STOP (M8037 ON)")
        time.sleep(0.1)

        # 2. Enter program write mode (M8118 ON)
        self._expect_ack(build_force_on(FX_PROGRAM_WRITE_MODE_ADDR), "enter program write mode (M8118 ON)")

        # 3. Erase program area
        self._expect_ack(build_program_erase(), "erase program memory (F71)", timeout_ms=5000)

        # 4. Write E11 chunks starting at 0x805C
        for off in range(0, len(padded), step):
            chunk = padded[off : off + step]
            addr = LADDER_BASE_ADDR + off
            self._expect_ack(
                build_program_write(addr, chunk),
                f"E11 write 0x{addr:04X} ({len(chunk)} B)",
                timeout_ms=3000,
            )

        # 5. Exit program write mode (M8118 OFF)
        self._expect_ack(build_force_off(FX_PROGRAM_WRITE_MODE_ADDR), "exit program write mode (M8118 OFF)")

        # 6. Commit / checksum recalc + end online write
        self._expect_ack(build_program_commit(), "program commit (B)", timeout_ms=5000)
        self._expect_ack(build_online_write_end(), "online write end (EEA)", timeout_ms=3000)
        time.sleep(0.3)

        # 7. Resume RUN if requested
        status = self.run() if resume_run else self.get_status()
        if status.fatal_error:
            raise PlcProtocolError(
                f"PLC reported fatal error after ladder upload: {status.message}"
            )
        if verify_readback:
            readback = self.read_program_raw()
            if readback != ladder_bytes:
                raise PlcProtocolError(
                    f"Readback verification mismatch after E11 upload: "
                    f"wrote {len(ladder_bytes)} B, read back {len(readback)} B."
                )
        return status

    def restore_program(self, path: Path, *, resume_run: bool = True) -> PlcStatus:
        """Restore a backed-up `.bin` FX3U ladder image to the Easycon FX3UE PLC."""
        if not path.exists():
            raise PlcProtocolError(f"Backup file not found: {path}")
        ladder_bytes = path.read_bytes()
        return self.write_program_raw(ladder_bytes, resume_run=resume_run)

    def upload_ladder(
        self,
        instructions: list[str],
        *,
        resume_run: bool = True,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Compile FX3U mnemonic instructions and upload them to the Easycon FX3UE PLC."""
        bytecode = encode_fx3u_program(instructions, append_end=True)
        decoded = decode_fx3u_program(bytecode)
        if decoded.unknown_count > 0:
            raise PlcProtocolError(
                f"Encoded ladder contains {decoded.unknown_count} unknown tokens; aborting upload."
            )
        status = self.write_program_raw(bytecode, resume_run=resume_run, dry_run=dry_run)
        return {
            "dry_run": dry_run,
            "size_bytes": len(bytecode),
            "steps": len(bytecode) // 2,
            "sha256": hashlib.sha256(bytecode).hexdigest(),
            "status": status.model_dump(mode="json"),
        }

    def probe_protocol(
        self,
        capture_dir: Path | None = None,
        timeout_ms: int = 500,
    ) -> list[ProbeAttempt]:
        """Run strictly read-only protocol/framing probes against TCP 5556 and optionally log JSON."""
        plan: list[tuple[str, bytes]] = [
            ("enq_05", build_enq()),
            ("stx_02_rejected", build_device_read(0x8000, 4, stx=0x02)),
            ("stx_82_e00_d8000", build_device_read(0x8000, 4)),
            ("stx_82_e01_params_8000", build_program_read(PARAM_BASE_ADDR, 16)),
            ("stx_82_e01_ladder_805c", build_program_read(LADDER_BASE_ADDR, 16)),
            ("stx_82_e01_oob_0000_nak", build_fx_oob_e01()),
        ]

        attempts: list[ProbeAttempt] = []
        for label, tx_bytes in plan:
            rx_bytes: bytes | None = None
            try:
                rx_bytes = self.transport.exchange(tx_bytes, timeout_ms=timeout_ms)
                parsed = parse_fx_response(rx_bytes)
                if label == "enq_05":
                    summary = "ACK (0x06)"
                elif label == "stx_82_e00_d8000":
                    words = decode_words_le(parsed, 2)
                    summary = f"D8000={words[0]}, D8001={words[1]}"
                else:
                    summary = f"OK ({len(parsed)} B): {parsed.hex()}"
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

        if capture_dir is not None:
            capture_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_path = capture_dir / f"easycon_fx3ue_probe_{stamp}.json"
            payload = {
                "timestamp_utc": stamp,
                "host": self.host,
                "port": self.port,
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


def build_fx_oob_e01() -> bytes:
    """Build an out-of-range `E01 0x0000` read-only probe frame expected to elicit `0x15` NAK."""
    from ladder.drivers.easycon.protocol import build_fx_frame

    return build_fx_frame(b"E01000010")
