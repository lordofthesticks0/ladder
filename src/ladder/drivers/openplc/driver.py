"""OpenPLC / Hardware-Agnostic Modbus TCP & RTU PLC driver."""

from __future__ import annotations

import os
import socket
import struct
from pathlib import Path
from typing import Any, Literal

from serial.tools import list_ports

from ladder.core.driver import PlcDriver, PlcProtocolError, PlcTransportError
from ladder.core.ladder_ir import (
    ConnectionFieldSpec,
    DriverCapabilities,
    LadderCompileResult,
    LadderNode,
    LadderProgram,
    LadderRung,
    MemoryAreaSpec,
)
from ladder.core.models import (
    DiscoveredDevice,
    MemoryDataType,
    PlcInfo,
    PlcMode,
    PlcStatus,
    ReadResult,
    TransportType,
    WriteResult,
)
from ladder.core.registry import registry
from ladder.drivers.openplc.ladder_codec import (
    OPENPLC_INSTRUCTIONS,
    ladder_program_to_st,
    parse_st_or_json_to_ladder,
)
from ladder.drivers.openplc.memory_map import (
    OPENPLC_AREAS,
    parse_openplc_operand,
    resolve_modbus_bit_address,
    resolve_modbus_word_range,
)
from ladder.drivers.openplc.transport import (
    InMemoryModbusBackend,
    ModbusBackend,
    ModbusRtuBackend,
    ModbusTcpBackend,
)

DEFAULT_MODBUS_HOST = "127.0.0.1"
DEFAULT_MODBUS_TCP_PORT = 502


def _tcp_port_open(host: str, port: int, timeout_s: float = 0.2) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    try:
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def default_starter_ladder() -> LadderProgram:
    """Return a starter IEC 61131-3 LadderProgram for OpenPLC / Modbus targets."""
    return LadderProgram(
        driver="openplc",
        program_name="main",
        rungs=[
            LadderRung(
                id="rung-0",
                index=0,
                comment="Starter rung: %IX0.0 drives %QX0.0",
                nodes=[
                    LadderNode(
                        id="openplc-0-0",
                        kind="contact",
                        variant="default",
                        mnemonic="CONTACT_NO",
                        operand="%IX0.0",
                    ),
                    LadderNode(
                        id="openplc-0-1",
                        kind="coil",
                        variant="default",
                        mnemonic="COIL",
                        operand="%QX0.0",
                    ),
                ],
            )
        ],
        editable=True,
        notes=[
            "OpenPLC Modbus mapping: %QX -> Coils, %IX -> Discrete Inputs, %IW -> Input Registers, "
            "%QW -> HR 0+, %MW -> HR 1024+, %MD -> HR 2048+, or raw COIL/DI/IR/HR."
        ],
    )


@registry.register
class OpenPlcDriver(PlcDriver):
    """Hardware-agnostic OpenPLC / Modbus TCP & RTU driver."""

    name = "openplc"
    vendor = "OpenPLC / Modbus"
    supported_models = (
        "OpenPLC Runtime (Modbus TCP/RTU)",
        "Generic Modbus TCP PLC",
        "Generic Modbus RTU PLC",
    )

    def __init__(
        self,
        transport_mode: Literal["tcp", "rtu"] = "tcp",
        host: str = DEFAULT_MODBUS_HOST,
        port: int = DEFAULT_MODBUS_TCP_PORT,
        serial_port: str = "",
        baudrate: int = 9600,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: int = 1,
        unit_id: int = 1,
        timeout_s: float = 2.0,
        program_path: Path | None = None,
        backend: ModbusBackend | None = None,
    ) -> None:
        self.transport_mode = transport_mode
        self.host = host
        self.port = port
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self.unit_id = unit_id
        self.timeout_s = timeout_s
        self.program_path = program_path

        if backend is not None:
            self.backend: ModbusBackend = backend
        elif transport_mode == "rtu":
            if not serial_port:
                raise PlcTransportError("Modbus RTU requires a serial_port (e.g. /dev/ttyUSB0 or COM3).")
            self.backend = ModbusRtuBackend(
                port=serial_port,
                baudrate=baudrate,
                bytesize=bytesize,
                parity=parity,
                stopbits=stopbits,
                unit_id=unit_id,
                timeout_s=timeout_s,
            )
        else:
            self.backend = ModbusTcpBackend(
                host=host,
                port=port,
                unit_id=unit_id,
                timeout_s=timeout_s,
            )

    @property
    def transport_type(self) -> TransportType:
        if isinstance(self.backend, InMemoryModbusBackend):
            return TransportType.MOCK
        return TransportType.SERIAL if self.transport_mode == "rtu" else TransportType.ETHERNET_TCP

    @classmethod
    def discover(cls) -> list[DiscoveredDevice]:
        devices: list[DiscoveredDevice] = []
        env_hosts = os.environ.get("LADDER_MODBUS_HOSTS", "")
        hosts = [h.strip() for h in env_hosts.split(",") if h.strip()]
        for entry in hosts:
            if ":" in entry:
                h, p_str = entry.rsplit(":", 1)
                p = int(p_str)
            else:
                h, p = entry, DEFAULT_MODBUS_TCP_PORT
            if _tcp_port_open(h, p):
                devices.append(
                    DiscoveredDevice(
                        vendor=cls.vendor,
                        model_hint="OpenPLC / Modbus TCP Target",
                        driver_name=cls.name,
                        transport=TransportType.ETHERNET_TCP,
                        identifier=f"modbus-tcp://{h}:{p}",
                        friendly_name=f"Modbus TCP ({h}:{p})",
                        driver_service="modbus-tcp",
                        ready=True,
                        diagnostics=f"TCP port {p} open on {h}.",
                    )
                )

        try:
            ports = list(list_ports.comports())
        except Exception:
            ports = []

        for port_info in ports:
            dev = port_info.device
            if not dev:
                continue
            desc = port_info.description or "Serial Port"
            devices.append(
                DiscoveredDevice(
                    vendor=cls.vendor,
                    model_hint="Modbus RTU Serial Candidate",
                    driver_name=cls.name,
                    transport=TransportType.SERIAL,
                    identifier=f"modbus-rtu://{dev}",
                    friendly_name=f"Serial ({dev}: {desc})",
                    driver_service="modbus-rtu",
                    ready=True,
                    diagnostics="Available serial port for Modbus RTU.",
                )
            )
        return devices

    def connect(self) -> None:
        self.backend.open()

    def disconnect(self) -> None:
        self.backend.close()

    def raw_exchange(self, payload: bytes, timeout_ms: int = 2000) -> bytes:
        raise PlcProtocolError(
            "OpenPlcDriver operates at the Modbus register/coil layer; raw_exchange() is not used."
        )

    def get_info(self) -> PlcInfo:
        if not self.backend.is_open:
            raise PlcTransportError("OpenPLC / Modbus driver is not connected.")
        target = (
            f"rtu://{self.serial_port}@{self.baudrate}"
            if self.transport_mode == "rtu"
            else f"tcp://{self.host}:{self.port}"
        )
        return PlcInfo(
            vendor=self.vendor,
            model=f"OpenPLC / Modbus ({self.transport_mode.upper()})",
            series=f"unit={self.unit_id}",
            firmware_version=None,
            transport=self.transport_type,
            metadata={
                "target": target,
                "unit_id": self.unit_id,
                "transport_mode": self.transport_mode,
            },
        )

    def get_status(self) -> PlcStatus:
        if not self.backend.is_open:
            raise PlcTransportError("OpenPLC / Modbus driver is not connected.")
        # Probe holding register 0 or coil 0 read-only to confirm slave responsiveness
        try:
            self.backend.read_coils(0, 1)
            msg = "Modbus target responding (FC 01 coil 0 readable)."
        except Exception:
            self.backend.read_holding_registers(0, 1)
            msg = "Modbus target responding (FC 03 holding register 0 readable)."
        return PlcStatus(
            mode=PlcMode.RUN,
            fatal_error=False,
            non_fatal_error=False,
            message=msg,
        )

    def read_memory(self, area: str, address: int, count: int = 1) -> ReadResult:
        spec, modbus_start, total_items = resolve_modbus_word_range(
            area, address, count=count, for_write=False
        )
        if spec.modbus_table == "coil":
            bits = self.backend.read_coils(modbus_start, total_items)
            values = [
                sum((1 << b) for b in range(8) if bits[i * 8 + b])
                if spec.canonical_name == "QX"
                else (1 if bits[i] else 0)
                for i in range(count)
            ]
        elif spec.modbus_table == "discrete_input":
            bits = self.backend.read_discrete_inputs(modbus_start, total_items)
            values = [
                sum((1 << b) for b in range(8) if bits[i * 8 + b])
                if spec.canonical_name == "IX"
                else (1 if bits[i] else 0)
                for i in range(count)
            ]
        elif spec.modbus_table == "input_register":
            values = self.backend.read_input_registers(modbus_start, total_items)
        else:
            regs = self.backend.read_holding_registers(modbus_start, total_items)
            if spec.data_type == MemoryDataType.DWORD:
                values = [((regs[i * 2] & 0xFFFF) << 16) | (regs[i * 2 + 1] & 0xFFFF) for i in range(count)]
            else:
                values = regs

        fmt = "08X" if spec.data_type == MemoryDataType.DWORD else "04X"
        return ReadResult(
            area=spec.canonical_name,
            address=address,
            count=count,
            values=values,
            hex_values=[f"0x{v:{fmt}}" for v in values],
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
        spec, modbus_start, _ = resolve_modbus_word_range(
            area, address, count=len(values), for_write=True
        )
        if spec.data_type == MemoryDataType.DWORD:
            regs: list[int] = []
            for v in values:
                if v < 0 or v > 0xFFFFFFFF:
                    raise PlcProtocolError(f"Dword value {v} out of range [0..0xFFFFFFFF].")
                packed = struct.pack(">I", v)
                w_hi, w_lo = struct.unpack(">2H", packed)
                regs.extend([w_hi, w_lo])
        elif spec.modbus_table == "coil":
            regs = [int(v) & 0xFF for v in values]
        else:
            for v in values:
                if v < 0 or v > 0xFFFF:
                    raise PlcProtocolError(f"Word value {v} out of range [0..65535].")
            regs = [int(v) & 0xFFFF for v in values]

        if dry_run:
            return WriteResult(
                area=spec.canonical_name,
                address=address,
                values=values,
                dry_run=True,
                acknowledged=False,
            )

        if spec.modbus_table == "coil":
            if spec.canonical_name == "QX":
                bools: list[bool] = []
                for byte_val in regs:
                    for b in range(8):
                        bools.append(bool((byte_val >> b) & 1))
                self.backend.write_coils(modbus_start, bools)
            else:
                self.backend.write_coils(modbus_start, [bool(v) for v in regs])
        else:
            if len(regs) == 1:
                self.backend.write_register(modbus_start, regs[0])
            else:
                self.backend.write_registers(modbus_start, regs)

        return WriteResult(
            area=spec.canonical_name,
            address=address,
            values=values,
            dry_run=False,
            acknowledged=True,
        )

    def read_bit(self, area: str, word: int, bit: int) -> bool:
        spec, modbus_addr, reg_bit = resolve_modbus_bit_address(area, word, bit, for_write=False)
        if spec.modbus_table == "coil":
            return self.backend.read_coils(modbus_addr, 1)[0]
        if spec.modbus_table == "discrete_input":
            return self.backend.read_discrete_inputs(modbus_addr, 1)[0]
        reg_val = self.backend.read_holding_registers(modbus_addr, 1)[0]
        assert reg_bit is not None
        return bool((reg_val >> reg_bit) & 1)

    def write_bit(
        self,
        area: str,
        word: int,
        bit: int,
        value: bool,
        dry_run: bool = False,
    ) -> WriteResult:
        spec, modbus_addr, reg_bit = resolve_modbus_bit_address(area, word, bit, for_write=True)
        if dry_run:
            return WriteResult(
                area=spec.canonical_name,
                address=word,
                bit=bit,
                values=[1 if value else 0],
                dry_run=True,
                acknowledged=False,
            )

        if spec.modbus_table == "coil":
            self.backend.write_coil(modbus_addr, bool(value))
        else:
            assert reg_bit is not None
            current = self.backend.read_holding_registers(modbus_addr, 1)[0]
            updated = (current | (1 << reg_bit)) if value else (current & ~(1 << reg_bit))
            self.backend.write_register(modbus_addr, updated)

        return WriteResult(
            area=spec.canonical_name,
            address=word,
            bit=bit,
            values=[1 if value else 0],
            dry_run=False,
            acknowledged=True,
        )

    def read_operand_bool(self, operand: str) -> bool:
        """Resolve an OpenPLC/Modbus operand string (`%QX0.0`, `%IX0.0`, `COIL:0`, etc.) to bool."""
        area, word, bit = parse_openplc_operand(operand)
        if bit is None:
            res = self.read_memory(area, word, count=1)
            return bool(res.values[0])
        return self.read_bit(area, word, bit)

    @classmethod
    def capabilities(cls) -> DriverCapabilities:
        areas = [
            MemoryAreaSpec(
                name=spec.canonical_name,
                data_type=spec.data_type.value,  # type: ignore[arg-type]
                writable=spec.writable,
                bit_addressable=spec.bit_addressable,
                min_address=spec.min_address,
                max_address=spec.max_address,
                description=spec.description,
            )
            for spec in OPENPLC_AREAS.values()
        ]
        connection_fields = [
            ConnectionFieldSpec(
                name="transport_mode",
                label="Transport",
                field_type="select",
                default="tcp",
                options=["tcp", "rtu"],
                description="Modbus TCP (Ethernet) or Modbus RTU (Serial RS-485)",
            ),
            ConnectionFieldSpec(
                name="host",
                label="Host (TCP)",
                field_type="text",
                default=DEFAULT_MODBUS_HOST,
                description="Modbus TCP / OpenPLC Runtime host IP",
            ),
            ConnectionFieldSpec(
                name="port",
                label="Port (TCP)",
                field_type="number",
                default=DEFAULT_MODBUS_TCP_PORT,
                description="Modbus TCP port (default 502)",
            ),
            ConnectionFieldSpec(
                name="serial_port",
                label="Serial Port (RTU)",
                field_type="text",
                default="/dev/ttyUSB0",
                description="Serial device path for Modbus RTU",
            ),
            ConnectionFieldSpec(
                name="baudrate",
                label="Baudrate (RTU)",
                field_type="number",
                default=9600,
                description="Modbus RTU baudrate (e.g. 9600, 19200, 115200)",
            ),
            ConnectionFieldSpec(
                name="unit_id",
                label="Unit / Slave ID",
                field_type="number",
                default=1,
                description="Modbus slave/unit identifier (1..247)",
            ),
        ]
        return DriverCapabilities(
            driver_name=cls.name,
            vendor=cls.vendor,
            display_name="OpenPLC / Modbus (TCP & RTU)",
            supported_models=list(cls.supported_models),
            transports=["ethernet_tcp", "serial"],
            supports_ladder_read=True,
            supports_ladder_write=True,
            supports_memory_read=True,
            supports_memory_write=True,
            supports_bit_read=True,
            supports_bit_write=True,
            memory_areas=areas,
            instructions=list(OPENPLC_INSTRUCTIONS),
            connection_fields=connection_fields,
        )

    def read_ladder_ir(self) -> LadderProgram:
        """Load the workspace `.ladder.json` / `.st` program if configured, else starter ladder."""
        if self.program_path is not None and self.program_path.exists():
            return parse_st_or_json_to_ladder(self.program_path.read_text(encoding="utf-8"))
        return default_starter_ladder()

    def compile_ladder_ir(self, program: LadderProgram) -> LadderCompileResult:
        """Compile a LadderProgram IR into OpenPLC IEC 61131-3 Structured Text (.st)."""
        try:
            st_code = ladder_program_to_st(program)
        except PlcProtocolError as exc:
            return LadderCompileResult(
                driver=self.name,
                valid=False,
                errors=[str(exc)],
            )
        return LadderCompileResult(
            driver=self.name,
            valid=True,
            mnemonics=[line.strip() for line in st_code.splitlines() if line.strip()],
            code=st_code,
            code_language="iec-61131-3-st",
            size_bytes=len(st_code.encode("utf-8")),
            warnings=[
                "Modbus TCP/RTU operates on live registers & coils; compiled IEC 61131-3 ST can be saved for OpenPLC Runtime."
            ],
        )

    def write_ladder_ir(
        self,
        program: LadderProgram,
        *,
        dry_run: bool = False,
        out_path: Path | None = None,
    ) -> dict[str, Any]:
        """Compile LadderProgram to IEC 61131-3 ST and optionally save `.st` + `.ladder.json`."""
        compiled = self.compile_ladder_ir(program)
        if not compiled.valid:
            raise PlcProtocolError("; ".join(compiled.errors))

        target = out_path or self.program_path or Path("captures/openplc_main.st")
        if dry_run:
            return {
                "dry_run": True,
                "driver": self.name,
                "output_path": str(target),
                "code": compiled.code,
                "size_bytes": compiled.size_bytes,
            }

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(compiled.code, encoding="utf-8")
        json_path = target.with_suffix(".ladder.json")
        json_path.write_text(program.model_dump_json(indent=2), encoding="utf-8")
        return {
            "dry_run": False,
            "driver": self.name,
            "output_path": str(target),
            "ladder_json_path": str(json_path),
            "size_bytes": compiled.size_bytes,
        }
