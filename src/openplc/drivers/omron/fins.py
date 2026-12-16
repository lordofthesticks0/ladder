"""Pure-Python Omron FINS (Factory Interface Network Service) frame builder and parser."""

from __future__ import annotations

from dataclasses import dataclass

from openplc.core.driver import PlcProtocolError
from openplc.core.models import PlcInfo, PlcMode, PlcStatus, TransportType

FINS_END_CODES: dict[int, str] = {
    0x0000: "Normal completion",
    0x0001: "Service canceled",
    0x0101: "Local node not in network",
    0x0102: "Token timeout",
    0x0103: "Retries failed",
    0x0104: "Too many send frames",
    0x0105: "Node address range error",
    0x0106: "Node address duplication",
    0x0201: "Destination node not in network",
    0x0202: "Unit missing",
    0x0203: "Third node missing",
    0x0204: "Destination node busy",
    0x0205: "Response timeout",
    0x0301: "Communications controller error",
    0x0302: "CPU unit error",
    0x0303: "Controller error",
    0x0304: "Unit number error",
    0x0401: "Undefined command",
    0x0402: "Not supported by model/version",
    0x0501: "Destination address setting error",
    0x0502: "No routing tables",
    0x0503: "Routing table error",
    0x0504: "Too many relays",
    0x1001: "Command too long",
    0x1002: "Command too short",
    0x1003: "Elements/data don't match",
    0x1004: "Command format error",
    0x1005: "Header error",
    0x1101: "Area classification missing",
    0x1102: "Access size error",
    0x1103: "Address range error",
    0x1104: "Address range exceeded",
    0x1106: "Program missing",
    0x1109: "Relational error",
    0x110A: "Duplicate data access",
    0x110B: "Response too long",
    0x110C: "Parameter error",
    0x2002: "Protected",
    0x2003: "Table missing",
    0x2004: "Data missing",
    0x2005: "Program missing",
    0x2006: "File missing",
    0x2007: "Data mismatch",
    0x2101: "Read-only",
    0x2102: "Protected (write-protected switch/mode)",
    0x2103: "Cannot register",
    0x2105: "Program missing",
    0x2106: "File missing",
    0x2107: "File name already exists",
    0x2108: "Cannot change",
    0x2201: "Not possible during execution",
    0x2202: "Not possible while running",
    0x2203: "Wrong PLC mode (PROGRAM)",
    0x2204: "Wrong PLC mode (DEBUG)",
    0x2205: "Wrong PLC mode (MONITOR)",
    0x2206: "Wrong PLC mode (RUN)",
    0x2207: "Specified node not polling node",
    0x2208: "Step cannot be executed",
    0x2301: "File device missing",
    0x2302: "Memory missing",
    0x2303: "Clock missing",
    0x2401: "Table missing",
    0x2502: "Memory error",
    0x2503: "I/O setting error",
    0x2504: "Too many I/O points",
    0x2505: "CPU bus error",
    0x2506: "I/O duplication",
    0x2507: "I/O bus error",
    0x2509: "SYSMAC BUS/2 error",
    0x250A: "CPU bus unit error",
    0x250D: "SYSMAC BUS No. duplication",
    0x250F: "Memory error",
    0x2510: "SYSMAC BUS terminator missing",
    0x2601: "No protection",
    0x2602: "Incorrect password",
    0x2604: "Protected",
    0x2605: "Service already executing",
}


@dataclass(frozen=True)
class FinsHeader:
    """Standard 10-byte Omron FINS frame header."""

    icf: int = 0x80
    rsv: int = 0x00
    gct: int = 0x02
    dna: int = 0x00
    da1: int = 0x00
    da2: int = 0x00
    sna: int = 0x00
    sa1: int = 0x00
    sa2: int = 0x00
    sid: int = 0x01

    def to_bytes(self) -> bytes:
        return bytes(
            (
                self.icf & 0xFF,
                self.rsv & 0xFF,
                self.gct & 0xFF,
                self.dna & 0xFF,
                self.da1 & 0xFF,
                self.da2 & 0xFF,
                self.sna & 0xFF,
                self.sa1 & 0xFF,
                self.sa2 & 0xFF,
                self.sid & 0xFF,
            )
        )

    @classmethod
    def from_bytes(cls, data: bytes) -> FinsHeader:
        if len(data) < 10:
            raise PlcProtocolError(f"FINS header requires at least 10 bytes, got {len(data)}.")
        return cls(
            icf=data[0],
            rsv=data[1],
            gct=data[2],
            dna=data[3],
            da1=data[4],
            da2=data[5],
            sna=data[6],
            sa1=data[7],
            sa2=data[8],
            sid=data[9],
        )


@dataclass(frozen=True)
class FinsResponse:
    """Decoded Omron FINS response frame."""

    header: FinsHeader
    mrc: int
    src: int
    end_code: int
    data: bytes
    raw: bytes

    @property
    def is_ok(self) -> bool:
        return (self.end_code & 0x7F3F) == 0

    @property
    def end_code_description(self) -> str:
        masked = self.end_code & 0x7F3F
        return FINS_END_CODES.get(masked, FINS_END_CODES.get(self.end_code, f"Unknown FINS end code 0x{self.end_code:04X}"))


def build_controller_data_read(
    header: FinsHeader | None = None,
    detail: int | None = None,
) -> bytes:
    """Build FINS 05 01 (Controller Data Read) command frame."""
    hdr = (header or FinsHeader()).to_bytes()
    if detail is None:
        return hdr + bytes((0x05, 0x01))
    return hdr + bytes((0x05, 0x01, detail & 0xFF))


def build_controller_status_read(header: FinsHeader | None = None) -> bytes:
    """Build FINS 06 01 (Controller Status Read) command frame."""
    hdr = (header or FinsHeader()).to_bytes()
    return hdr + bytes((0x06, 0x01))


def build_memory_area_read(
    area_code: int,
    address: int,
    count: int = 1,
    bit: int = 0,
    header: FinsHeader | None = None,
) -> bytes:
    """Build FINS 01 01 (Memory Area Read) command frame."""
    if count < 1 or count > 0xFFFF:
        raise PlcProtocolError(f"Read count out of range: {count}")
    hdr = (header or FinsHeader()).to_bytes()
    cmd = bytes(
        (
            0x01,
            0x01,
            area_code & 0xFF,
            (address >> 8) & 0xFF,
            address & 0xFF,
            bit & 0xFF,
            (count >> 8) & 0xFF,
            count & 0xFF,
        )
    )
    return hdr + cmd


def build_memory_area_write(
    area_code: int,
    address: int,
    values: list[int],
    bit: int = 0,
    *,
    is_bit: bool = False,
    header: FinsHeader | None = None,
) -> bytes:
    """Build FINS 01 02 (Memory Area Write) command frame."""
    if not values:
        raise PlcProtocolError("Write values must not be empty.")
    count = len(values)
    hdr = (header or FinsHeader()).to_bytes()
    payload = bytearray(
        (
            0x01,
            0x02,
            area_code & 0xFF,
            (address >> 8) & 0xFF,
            address & 0xFF,
            bit & 0xFF,
            (count >> 8) & 0xFF,
            count & 0xFF,
        )
    )
    if is_bit:
        for val in values:
            payload.append(0x01 if val else 0x00)
    else:
        for val in values:
            if val < 0 or val > 0xFFFF:
                raise PlcProtocolError(f"Word value {val} out of 16-bit unsigned range [0..65535].")
            payload.append((val >> 8) & 0xFF)
            payload.append(val & 0xFF)
    return hdr + bytes(payload)


def build_run(
    mode: PlcMode = PlcMode.MONITOR,
    program_number: int = 0xFFFF,
    header: FinsHeader | None = None,
) -> bytes:
    """Build FINS 04 01 (RUN) command frame."""
    mode_map = {
        PlcMode.MONITOR: 0x02,
        PlcMode.RUN: 0x04,
    }
    if mode not in mode_map:
        raise PlcProtocolError(f"FINS 04 01 supports MONITOR or RUN mode, got {mode}.")
    hdr = (header or FinsHeader()).to_bytes()
    return hdr + bytes(
        (
            0x04,
            0x01,
            (program_number >> 8) & 0xFF,
            program_number & 0xFF,
            mode_map[mode],
        )
    )


def build_stop(header: FinsHeader | None = None) -> bytes:
    """Build FINS 04 02 (STOP / PROGRAM) command frame."""
    hdr = (header or FinsHeader()).to_bytes()
    return hdr + bytes((0x04, 0x02))


def parse_fins_response(
    raw: bytes,
    expected_mrc: int | None = None,
    expected_src: int | None = None,
    expected_sid: int | None = None,
) -> FinsResponse:
    """Parse a binary FINS response frame and validate command/end codes."""
    if len(raw) < 14:
        raise PlcProtocolError(
            f"FINS response too short ({len(raw)} bytes, need at least 14): {raw.hex(' ')}"
        )

    header = FinsHeader.from_bytes(raw[:10])
    mrc = raw[10]
    src = raw[11]
    end_code = (raw[12] << 8) | raw[13]
    data = raw[14:]

    if expected_sid is not None and header.sid != expected_sid:
        raise PlcProtocolError(
            f"FINS SID mismatch: expected 0x{expected_sid:02X}, got 0x{header.sid:02X}."
        )
    if expected_mrc is not None and mrc != expected_mrc:
        raise PlcProtocolError(
            f"FINS MRC mismatch: expected 0x{expected_mrc:02X}, got 0x{mrc:02X}."
        )
    if expected_src is not None and src != expected_src:
        raise PlcProtocolError(
            f"FINS SRC mismatch: expected 0x{expected_src:02X}, got 0x{src:02X}."
        )

    response = FinsResponse(
        header=header,
        mrc=mrc,
        src=src,
        end_code=end_code,
        data=data,
        raw=raw,
    )
    if not response.is_ok:
        raise PlcProtocolError(
            f"FINS command {mrc:02X} {src:02X} failed with end code "
            f"0x{end_code:04X}: {response.end_code_description}"
        )
    return response


def parse_controller_data_read(
    response: FinsResponse,
    transport: TransportType = TransportType.USB,
) -> PlcInfo:
    """Decode a FINS 05 01 response into normalized PlcInfo."""
    if len(response.data) < 40:
        raise PlcProtocolError(
            f"FINS 05 01 response payload too short ({len(response.data)} bytes, expected >= 40)."
        )
    model_raw = response.data[:20]
    version_raw = response.data[20:40]
    model = model_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
    version = version_raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()

    series = model.split("-", 1)[0] if "-" in model else (model[:4] if model else None)
    return PlcInfo(
        vendor="Omron",
        model=model or "Unknown Omron PLC",
        firmware_version=version or None,
        series=series,
        transport=transport,
        raw_response_hex=response.raw.hex(" "),
        metadata={
            "extra_bytes_hex": response.data[40:].hex(" ") if len(response.data) > 40 else "",
        },
    )


def parse_controller_status_read(response: FinsResponse) -> PlcStatus:
    """Decode a FINS 06 01 response into normalized PlcStatus."""
    if len(response.data) < 2:
        raise PlcProtocolError(
            f"FINS 06 01 response payload too short ({len(response.data)} bytes, expected >= 2)."
        )

    status_byte = response.data[0]
    mode_byte = response.data[1]
    mode_map = {
        0x00: PlcMode.PROGRAM,
        0x02: PlcMode.MONITOR,
        0x04: PlcMode.RUN,
    }
    mode = mode_map.get(mode_byte, PlcMode.UNKNOWN)

    fatal_error = False
    non_fatal_error = False
    error_code: int | None = None

    if len(response.data) >= 4:
        fatal_flags = (response.data[2] << 8) | response.data[3]
        fatal_error = fatal_flags != 0
    if len(response.data) >= 6:
        non_fatal_flags = (response.data[4] << 8) | response.data[5]
        non_fatal_error = non_fatal_flags != 0
    if len(response.data) >= 8:
        code = (response.data[6] << 8) | response.data[7]
        if code != 0:
            error_code = code

    if status_byte & 0x80:
        fatal_error = True

    return PlcStatus(
        mode=mode,
        fatal_error=fatal_error,
        non_fatal_error=non_fatal_error,
        error_code=error_code,
        raw_status_bytes_hex=response.data.hex(" "),
        message=f"CPU mode={mode.value}, status_byte=0x{status_byte:02X}",
    )


def decode_word_values(data: bytes, expected_count: int) -> list[int]:
    """Decode big-endian 16-bit words from a FINS 01 01 response payload."""
    expected_bytes = expected_count * 2
    if len(data) < expected_bytes:
        raise PlcProtocolError(
            f"Expected {expected_bytes} bytes for {expected_count} words, got {len(data)}."
        )
    return [(data[i] << 8) | data[i + 1] for i in range(0, expected_bytes, 2)]


@dataclass(frozen=True)
class ProgramAreaChunk:
    """Decoded FINS 03 06 (Program Area Read) chunk."""

    program_number: int
    offset: int
    data: bytes
    is_last: bool
    end_code: int


def build_program_area_read(
    offset: int,
    num_bytes: int = 256,
    program_number: int = 0xFFFF,
    header: FinsHeader | None = None,
) -> bytes:
    """Build FINS 03 06 (Program Area Read) command frame."""
    if offset < 0:
        raise PlcProtocolError(f"Program offset must be >= 0, got {offset}.")
    if num_bytes < 1 or num_bytes > 0xFFFF:
        raise PlcProtocolError(f"Program read size out of range: {num_bytes}.")
    hdr = (header or FinsHeader()).to_bytes()
    return (
        hdr
        + bytes((0x03, 0x06))
        + (program_number & 0xFFFF).to_bytes(2, "big")
        + (offset & 0xFFFFFFFF).to_bytes(4, "big")
        + (num_bytes & 0xFFFF).to_bytes(2, "big")
    )


def parse_program_area_read(raw: bytes, expected_sid: int | None = None) -> ProgramAreaChunk:
    """Parse FINS 03 06 response, handling end code 0x1104 on the final UM chunk."""
    if len(raw) < 22:
        raise PlcProtocolError(
            f"FINS 03 06 response too short ({len(raw)} bytes, need >= 22): {raw.hex(' ')}"
        )

    header = FinsHeader.from_bytes(raw[:10])
    mrc, src = raw[10], raw[11]
    if (mrc, src) != (0x03, 0x06):
        raise PlcProtocolError(f"Expected FINS 03 06 response, got {mrc:02X} {src:02X}.")
    if expected_sid is not None and header.sid != expected_sid:
        raise PlcProtocolError(
            f"FINS SID mismatch: expected 0x{expected_sid:02X}, got 0x{header.sid:02X}."
        )

    end_code = (raw[12] << 8) | raw[13]
    masked_end = end_code & 0x7F3F
    prog_no = int.from_bytes(raw[14:16], "big")
    beg = int.from_bytes(raw[16:20], "big")
    size_word = int.from_bytes(raw[20:22], "big")
    is_last = bool(size_word & 0x8000)
    nbytes = size_word & 0x7FFF

    if masked_end not in (0x0000, 0x1104) or (masked_end == 0x1104 and not is_last):
        desc = FINS_END_CODES.get(masked_end, f"Unknown FINS end code 0x{end_code:04X}")
        raise PlcProtocolError(f"FINS 03 06 failed with end code 0x{end_code:04X}: {desc}")

    if len(raw) < 22 + nbytes:
        raise PlcProtocolError(
            f"FINS 03 06 truncated chunk: expected {nbytes} data bytes, got {len(raw) - 22}."
        )

    return ProgramAreaChunk(
        program_number=prog_no,
        offset=beg,
        data=raw[22 : 22 + nbytes],
        is_last=is_last,
        end_code=end_code,
    )


def build_program_area_write(
    offset: int,
    data: bytes,
    is_last: bool = False,
    program_number: int = 0xFFFF,
    header: FinsHeader | None = None,
) -> bytes:
    """Build FINS 03 07 (Program Area Write) command frame."""
    if offset < 0 or offset % 4 != 0:
        raise PlcProtocolError(f"Program write offset must be >= 0 and a multiple of 4, got {offset}.")
    if not data or len(data) % 4 != 0 or len(data) > 996:
        raise PlcProtocolError(
            f"Program write chunk size must be 4..996 and a multiple of 4, got {len(data)}."
        )
    size_word = len(data) | (0x8000 if is_last else 0)
    hdr = (header or FinsHeader()).to_bytes()
    return (
        hdr
        + bytes((0x03, 0x07))
        + (program_number & 0xFFFF).to_bytes(2, "big")
        + (offset & 0xFFFFFFFF).to_bytes(4, "big")
        + size_word.to_bytes(2, "big")
        + data
    )


def build_forced_set_reset(
    area_code: int,
    word: int,
    bit: int,
    spec: int,
    header: FinsHeader | None = None,
) -> bytes:
    """Build FINS 23 01 (Forced Set/Reset) command for 1 bit."""
    if bit < 0 or bit > 15:
        raise PlcProtocolError(f"Bit offset must be in 0..15, got {bit}.")
    hdr = (header or FinsHeader()).to_bytes()
    return (
        hdr
        + bytes((0x23, 0x01))
        + (1).to_bytes(2, "big")
        + (spec & 0xFFFF).to_bytes(2, "big")
        + bytes((area_code & 0xFF,))
        + (word & 0xFFFF).to_bytes(2, "big")
        + bytes((bit & 0xFF,))
    )


def build_forced_set_reset_cancel(header: FinsHeader | None = None) -> bytes:
    """Build FINS 23 02 (Forced Set/Reset Cancel) command frame."""
    hdr = (header or FinsHeader()).to_bytes()
    return hdr + bytes((0x23, 0x02))
