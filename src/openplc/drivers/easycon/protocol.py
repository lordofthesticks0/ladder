"""Pure-Python Easycon FX3UE TCP 5556 framing, command builders, and status parsers."""

from __future__ import annotations

import struct
from typing import Any

from openplc.core.driver import PlcProtocolError
from openplc.core.models import PlcInfo, PlcMode, PlcStatus, TransportType

FX_REQ_STX = 0x82
FX_RESP_STX = 0x02
FX_ETX = 0x03
FX_ENQ = 0x05
FX_ACK = 0x06
FX_NAK = 0x15

# Verified Easycon FX3UE E7/E8 bit-force addresses ((E00_byte_addr - 0x8000) * 8 + bit)
FX_REMOTE_RUN_ENABLE_ADDR = 0x6023  # M8035: Enable forced RUN mode
FX_REMOTE_RUN_EXEC_ADDR = 0x6024  # M8036: Forced RUN signal
FX_REMOTE_STOP_ADDR = 0x6025  # M8037: Forced STOP signal
FX_PROGRAM_WRITE_MODE_ADDR = 0x6076  # M8118: Enter/exit program flash write mode

# Verified GX Works2 32,000-step program memory erase/fill body
FX_PROGRAM_ERASE_BODY = b"F71805C1FD5C0FF"
FX_ONLINE_WRITE_END_BODY = b"EEA2001FFFF"

FX3U_ERROR_CODES: dict[int, str] = {
    0: "No abnormality",
    6101: "Power failure data inspection error (CPU internal FLASH)",
    6102: "External FLASH detection error",
    6103: "Error in external FLASH inspection ID",
    6105: "Monitor action (internal watchdog timeout)",
    6106: "Logic error",
    6206: "CAN parameter verification error",
    6210: "CAN initialization error",
    6211: "CAN extension receive address error",
    6212: "CAN received data interfered",
    6213: "CAN extended return error flag",
    6214: "CAN receive timeout flag",
    6215: "CAN illegal slave address",
    6216: "CAN extension function mismatch",
    6306: "Receive timeout during serial/data wrap",
    6307: "RS/RS2/ADPRW used while serial port not opened",
    6308: "D8400 baud rate out of range",
    6309: "D8400 7-bit data cannot use no-parity",
    6310: "RS/RS2 used while D8400 not enabled",
    6314: "D8420 baud rate out of range",
    6315: "D8420 7-bit data cannot use no-parity",
    6340: "D8400 does not enable MODBUS master function",
    6341: "RS485-1 MODBUS ADPRW slave address error",
    6342: "RS485-1 MODBUS ADPRW function code error",
    6343: "RS485-1 MODBUS ADPRW instruction length error",
    6344: "RS485-1 MODBUS received data verification error",
    6345: "RS485-1 MODBUS station/command mismatch",
    6346: "RS485-1 MODBUS receive timeout",
    6360: "D8420 does not enable MODBUS master function",
    6361: "RS485-2 MODBUS ADPRW slave address error",
    6362: "RS485-2 MODBUS ADPRW function code error",
    6363: "RS485-2 MODBUS ADPRW instruction length error",
    6364: "RS485-2 MODBUS received data verification error",
    6365: "RS485-2 MODBUS station/command mismatch",
    6366: "RS485-2 MODBUS receive timeout",
    6368: "MODBUS TCP server/client or Ethernet function not enabled",
    6380: "CAN initialization failed",
    6390: "Ethernet parameter verification error",
    6391: "Ethernet port initialization failed (see D8406.b8-b15)",
    6392: "Communication with Ethernet W5500 timeout",
    6393: "IP address conflict",
    6399: "ENET is faulty (see D8418 for details)",
    6401: "Program checksum error",
    6409: "IO function parameter verification error",
    6411: "RD3A/WR3A used without AD/DA enhancements enabled",
    6504: "Duplicate Pn, In, or high-speed counter label",
    6505: "Element range out of range",
    6506: "Unsupported instruction used",
    6507: "Incorrect label (P63 used)",
    6510: "Wrong MC nesting number",
    6603: "MPS used more than 12 times",
    6605: "STL continuously used > 9 times or RET without STL",
    6606: "Interrupt/subroutine return mismatch",
    6609: "Loop error (other)",
    6614: "MPS is missing",
    6615: "MPP is missing",
    6619: "FOR~NEXT contains I/MC/MCR/IRET/STL/RST",
    6623: "Missing MC instruction",
    6625: "Invalid STL step state",
    6626: "STL contains MC/MCR/SRET/I/IRET",
    6627: "Missing RET after STL",
    6630: "Incorrect CALL/SRET relationship",
    6701: "CALL/CJ has no target label",
    6706: "Instruction element address or value out of range",
    6710: "SFWR(P) operand 1 equals operand 2",
    6711: "Analog AD input range setting error",
    6712: "Analog DA output range or data setting error",
    6715: "NTC resistance may be open circuit",
}

ENET_ERROR_CODES: dict[int, str] = {
    0: "No ENET error",
    753: "Invalid Ethernet adapter IP address",
    761: "Subnet mask outside allowable range",
    763: "Invalid default router IP address",
    764: "Ethernet IP and default router not in same subnet",
    850: "Failed to receive response from SNTP server",
    911: "Receive error during TCP/IP communication",
    1000: "MODBUS client FROM/TO length range error",
    1001: "MODBUS client FROM/TO unsupported command",
    1002: "MODBUS client FROM/TO protocol mismatch (D8438)",
    1003: "MODBUS client not connected to server",
    1004: "MODBUS client receiving timeout",
    1005: "MODBUS client FROM/TO slave address range error",
    1006: "MODBUS client command/address mismatch",
    1007: "MODBUS client transmission flag mismatch",
}


def compute_fx_checksum(body_with_etx: bytes) -> str:
    """Compute FX programming protocol 8-bit sum checksum as 2 uppercase ASCII hex chars."""
    return f"{sum(body_with_etx) & 0xFF:02X}"


def build_fx_frame(body: bytes, stx: int = FX_REQ_STX) -> bytes:
    """Wrap ASCII command payload in `[STX] + body + [ETX] + [SUM8_HEX]`."""
    if not body:
        raise PlcProtocolError("Cannot build FX frame with empty body.")
    body_etx = body + bytes((FX_ETX,))
    csum = compute_fx_checksum(body_etx).encode("ascii")
    return bytes((stx,)) + body_etx + csum


def build_enq() -> bytes:
    """Build single-byte FX ENQ handshake (`0x05`)."""
    return bytes((FX_ENQ,))


def build_device_read(address: int, num_bytes: int, *, stx: int = FX_REQ_STX) -> bytes:
    """Build FX3U extended device read (`E00 <addr4> <len2>`)."""
    if address < 0 or address > 0xFFFF:
        raise PlcProtocolError(f"E00 address out of 16-bit range: 0x{address:X}")
    if num_bytes < 1 or num_bytes > 255:
        raise PlcProtocolError(f"E00 read length must be in 1..255, got {num_bytes}.")
    body = f"E00{address:04X}{num_bytes:02X}".encode("ascii")
    return build_fx_frame(body, stx=stx)


def build_legacy_read(address: int, num_bytes: int, *, stx: int = FX_REQ_STX) -> bytes:
    """Build legacy FX2N read (`0 <addr4> <len2>`)."""
    if address < 0 or address > 0xFFFF:
        raise PlcProtocolError(f"Legacy read address out of 16-bit range: 0x{address:X}")
    if num_bytes < 1 or num_bytes > 254:
        raise PlcProtocolError(f"Legacy read length must be in 1..254, got {num_bytes}.")
    body = f"0{address:04X}{num_bytes:02X}".encode("ascii")
    return build_fx_frame(body, stx=stx)


def build_program_read(address: int, num_bytes: int, *, stx: int = FX_REQ_STX) -> bytes:
    """Build FX3U parameter/program read (`E01 <addr4> <len2>`, valid for `addr >= 0x8000`)."""
    if address < 0x8000 or address > 0xFFFF:
        raise PlcProtocolError(
            f"E01 program read address must be in 0x8000..0xFFFF, got 0x{address:04X}."
        )
    if num_bytes < 1 or num_bytes > 255:
        raise PlcProtocolError(f"E01 read length must be in 1..255, got {num_bytes}.")
    body = f"E01{address:04X}{num_bytes:02X}".encode("ascii")
    return build_fx_frame(body, stx=stx)


def build_device_write(address: int, data: bytes, *, stx: int = FX_REQ_STX) -> bytes:
    """Build FX3U extended device write (`E10 <addr4> <len2> <hex_bytes>`)."""
    if address < 0 or address > 0xFFFF:
        raise PlcProtocolError(f"E10 address out of 16-bit range: 0x{address:X}")
    if not data or len(data) > 255:
        raise PlcProtocolError(f"E10 write length must be in 1..255 bytes, got {len(data)}.")
    hex_data = data.hex().upper()
    body = f"E10{address:04X}{len(data):02X}{hex_data}".encode("ascii")
    return build_fx_frame(body, stx=stx)


def build_program_write(address: int, data: bytes, *, stx: int = FX_REQ_STX) -> bytes:
    """Build FX3U parameter/program write (`E11 <addr4> <len2> <hex_bytes>`, valid for `addr >= 0x8000`)."""
    if address < 0x8000 or address > 0xFFFF:
        raise PlcProtocolError(
            f"E11 program write address must be in 0x8000..0xFFFF, got 0x{address:04X}."
        )
    if not data or len(data) > 254:
        raise PlcProtocolError(f"E11 write length must be in 1..254 bytes, got {len(data)}.")
    hex_data = data.hex().upper()
    body = f"E11{address:04X}{len(data):02X}{hex_data}".encode("ascii")
    return build_fx_frame(body, stx=stx)


def build_force_on(bit_addr: int, *, stx: int = FX_REQ_STX) -> bytes:
    """Build FX3U extended Force ON (`E7 <lo_byte><hi_byte>`), byte-swapped 16-bit address."""
    if bit_addr < 0 or bit_addr > 0xFFFF:
        raise PlcProtocolError(f"E7 bit address out of 16-bit range: 0x{bit_addr:X}")
    swapped = f"{bit_addr & 0xFF:02X}{(bit_addr >> 8) & 0xFF:02X}"
    return build_fx_frame(f"E7{swapped}".encode("ascii"), stx=stx)


def build_force_off(bit_addr: int, *, stx: int = FX_REQ_STX) -> bytes:
    """Build FX3U extended Force OFF (`E8 <lo_byte><hi_byte>`), byte-swapped 16-bit address."""
    if bit_addr < 0 or bit_addr > 0xFFFF:
        raise PlcProtocolError(f"E8 bit address out of 16-bit range: 0x{bit_addr:X}")
    swapped = f"{bit_addr & 0xFF:02X}{(bit_addr >> 8) & 0xFF:02X}"
    return build_fx_frame(f"E8{swapped}".encode("ascii"), stx=stx)


def build_program_erase(*, stx: int = FX_REQ_STX) -> bytes:
    """Build GX Works2 FX3U program memory erase/fill command (`F71805C1FD5C0FF`)."""
    return build_fx_frame(FX_PROGRAM_ERASE_BODY, stx=stx)


def build_param_commit(*, stx: int = FX_REQ_STX) -> bytes:
    """Build GX Works2 FX3U parameter flash commit command (`E67`)."""
    return build_fx_frame(b"E67", stx=stx)


def build_program_commit(*, stx: int = FX_REQ_STX) -> bytes:
    """Build GX Works2 FX3U program flash commit / checksum recalculation command (`B`)."""
    return build_fx_frame(b"B", stx=stx)


def build_online_write_end(*, stx: int = FX_REQ_STX) -> bytes:
    """Build GX Works2 FX3U end-of-online-write session command (`EEA2001FFFF`)."""
    return build_fx_frame(FX_ONLINE_WRITE_END_BODY, stx=stx)


def parse_fx_response(raw: bytes) -> bytes:
    """Parse an FX response frame (`0x02 ... 0x03 SUM8`) or ACK/NAK and return decoded payload bytes."""
    if not raw:
        raise PlcProtocolError("Empty response received from Easycon PLC.")
    if len(raw) == 1:
        if raw[0] == FX_ACK:
            return b""
        if raw[0] == FX_NAK:
            raise PlcProtocolError("Easycon PLC returned NAK (0x15).")
        raise PlcProtocolError(f"Unexpected 1-byte reply from Easycon PLC: 0x{raw[0]:02X}")

    if raw[0] != FX_RESP_STX:
        raise PlcProtocolError(
            f"Expected Easycon response STX 0x02, got 0x{raw[0]:02X} ({raw.hex(' ')})."
        )
    etx_idx = raw.find(FX_ETX, 1)
    if etx_idx == -1 or len(raw) < etx_idx + 3:
        raise PlcProtocolError(f"Truncated Easycon FX response frame: {raw.hex(' ')}")

    expected_csum = compute_fx_checksum(raw[1 : etx_idx + 1])
    actual_csum = raw[etx_idx + 1 : etx_idx + 3].decode("ascii", errors="replace").upper()
    if actual_csum != expected_csum:
        raise PlcProtocolError(
            f"Easycon FX response checksum mismatch: expected {expected_csum}, got {actual_csum}."
        )

    hex_text = raw[1:etx_idx].decode("ascii", errors="strict")
    if len(hex_text) % 2 != 0:
        raise PlcProtocolError(f"Odd-length ASCII hex payload in FX response: {hex_text!r}")
    try:
        return bytes.fromhex(hex_text)
    except ValueError as exc:
        raise PlcProtocolError(f"Invalid hex character in FX response: {hex_text!r}") from exc


def decode_words_le(data: bytes, count: int) -> list[int]:
    """Decode `count` unsigned 16-bit little-endian integers from `data`."""
    expected = count * 2
    if len(data) < expected:
        raise PlcProtocolError(f"Expected at least {expected} bytes for {count} words, got {len(data)}.")
    return list(struct.unpack_from(f"<{count}H", data, 0))


def decode_dwords_le(data: bytes, count: int) -> list[int]:
    """Decode `count` unsigned 32-bit little-endian integers from `data`."""
    expected = count * 4
    if len(data) < expected:
        raise PlcProtocolError(f"Expected at least {expected} bytes for {count} dwords, got {len(data)}.")
    return list(struct.unpack_from(f"<{count}I", data, 0))


def _format_ip_words(low_word: int, high_word: int) -> str:
    return (
        f"{(high_word >> 8) & 0xFF}.{high_word & 0xFF}."
        f"{(low_word >> 8) & 0xFF}.{low_word & 0xFF}"
    )


def _format_mac_words(w8415: int, w8416: int, w8417: int) -> str:
    octets = (
        (w8417 >> 8) & 0xFF,
        w8417 & 0xFF,
        (w8416 >> 8) & 0xFF,
        w8416 & 0xFF,
        (w8415 >> 8) & 0xFF,
        w8415 & 0xFF,
    )
    return ":".join(f"{b:02X}" for b in octets)


def decode_plc_info(
    d8000_words: list[int],
    transport: TransportType = TransportType.ETHERNET_TCP,
    raw_hex: str | None = None,
) -> PlcInfo:
    """Decode Easycon FX3UE PlcInfo from `D8000..D8511` (up to 512 16-bit words)."""

    def reg(num: int) -> int:
        idx = num - 8000
        return d8000_words[idx] if 0 <= idx < len(d8000_words) else 0

    d8001 = reg(8001)
    if 24000 <= d8001 <= 24999:
        ver_num = d8001 % 1000
        fw_ver = f"{ver_num // 100}.{ver_num % 100:02d}"
    else:
        fw_ver = f"0x{d8001:04X}"

    d8002 = reg(8002)
    d8069 = reg(8069)
    capacity_steps = d8069 if d8069 > 0 else (d8002 * 1000 if d8002 > 0 else None)

    rtc_iso = None
    if reg(8018) >= 2000 and 1 <= reg(8017) <= 12 and 1 <= reg(8016) <= 31:
        rtc_iso = (
            f"{reg(8018):04d}-{reg(8017):02d}-{reg(8016):02d} "
            f"{reg(8015):02d}:{reg(8014):02d}:{reg(8013):02d}"
        )

    metadata: dict[str, Any] = {
        "cpu_code_d8001": d8001,
        "cpu_code_hex": f"0x{d8001:04X}",
        "program_capacity_steps": capacity_steps,
        "watchdog_timer_ms": reg(8000),
        "scan_time_ms": {
            "current": reg(8010) / 10.0,
            "min": reg(8011) / 10.0,
            "max": reg(8012) / 10.0,
        },
        "rtc": rtc_iso,
        "ip_address": _format_ip_words(reg(8380), reg(8381)),
        "subnet_mask": _format_ip_words(reg(8382), reg(8383)),
        "gateway": _format_ip_words(reg(8384), reg(8385)),
        "mac_address": _format_mac_words(reg(8415), reg(8416), reg(8417)),
        "w5500_version_d8413": reg(8413),
        "enet_conn_status_d8405": f"0x{reg(8405):04X}",
        "enet_adapter_status_d8406": f"0x{reg(8406):04X}",
        "rs485_1_format_d8400": f"0x{reg(8400):04X}",
        "rs485_1_mode_d8419": reg(8419),
        "rs485_2_format_d8420": f"0x{reg(8420):04X}",
        "rs485_2_mode_d8439": reg(8439),
    }

    return PlcInfo(
        vendor="Easycon",
        model="FX3UE",
        firmware_version=fw_ver,
        series="FX3U",
        transport=transport,
        raw_response_hex=raw_hex,
        metadata=metadata,
    )


def decode_plc_status(d8000_words: list[int], m8000_bytes: bytes) -> PlcStatus:
    """Decode Easycon FX3UE operating mode and fault flags from `D8000..` and `M8000..`."""

    def m_bit(m_num: int) -> bool:
        off = m_num - 8000
        byte_idx = off // 8
        bit_idx = off % 8
        if 0 <= byte_idx < len(m8000_bytes):
            return bool(m8000_bytes[byte_idx] & (1 << bit_idx))
        return False

    def d_reg(d_num: int) -> int:
        idx = d_num - 8000
        return d8000_words[idx] if 0 <= idx < len(d8000_words) else 0

    if m_bit(8000):
        mode = PlcMode.RUN
    elif m_bit(8001):
        mode = PlcMode.PROGRAM
    else:
        mode = PlcMode.UNKNOWN

    fatal_relays = (8061, 8064, 8065, 8066)
    non_fatal_relays = (8062, 8063, 8067)

    fatal_error = any(m_bit(m) for m in fatal_relays)
    non_fatal_error = any(m_bit(m) for m in non_fatal_relays)

    error_code: int | None = None
    messages: list[str] = [f"CPU mode={mode.value}"]

    for m_num in (*fatal_relays, *non_fatal_relays):
        if m_bit(m_num):
            code = d_reg(m_num)
            if error_code is None and code:
                error_code = code
            desc = FX3U_ERROR_CODES.get(code, f"Error {code}")
            messages.append(f"M{m_num}=ON (D{m_num}={code}: {desc})")

    d8418 = d_reg(8418)
    if d8418:
        enet_desc = ENET_ERROR_CODES.get(d8418, f"ENET error {d8418}")
        messages.append(f"D8418={d8418} ({enet_desc})")

    return PlcStatus(
        mode=mode,
        fatal_error=fatal_error,
        non_fatal_error=non_fatal_error,
        error_code=error_code,
        raw_status_bytes_hex=m8000_bytes[:16].hex(" "),
        message="; ".join(messages),
    )


def decode_enet_socket_table(overread: bytes) -> dict[str, Any]:
    """Decode the Easycon W5500 Ethernet config block observed at `E01 0x8000 +0x60..+0xBF`."""
    if len(overread) < 0xC0:
        raise PlcProtocolError(
            f"Expected at least 192 bytes from E01 0x8000 overread, got {len(overread)}."
        )
    ip_str = ".".join(str(b) for b in reversed(overread[0x64:0x68]))
    mask_str = ".".join(str(b) for b in reversed(overread[0x68:0x6C]))
    gw_str = ".".join(str(b) for b in reversed(overread[0x6C:0x70]))

    sockets: list[dict[str, Any]] = []
    base = 0x77
    for idx in range(8):
        rec = overread[base + idx * 9 : base + (idx + 1) * 9]
        if len(rec) < 9:
            break
        mode = rec[0]
        local_port = struct.unpack_from("<H", rec, 1)[0]
        dest_ip = ".".join(str(b) for b in reversed(rec[3:7]))
        dest_port = struct.unpack_from("<H", rec, 7)[0]
        sockets.append(
            {
                "socket": idx,
                "mode": mode,
                "local_port": local_port,
                "dest_ip": dest_ip,
                "dest_port": dest_port,
            }
        )

    return {
        "ip_address": ip_str,
        "subnet_mask": mask_str,
        "gateway": gw_str,
        "sockets": sockets,
    }


def format_hex_dump(data: bytes) -> str:
    """Format bytes into an offset + hex + ASCII dump string."""
    lines: list[str] = []
    for offset in range(0, len(data), 16):
        chunk = data[offset : offset + 16]
        hex_part = " ".join(f"{b:02x}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        lines.append(f"{offset:04x}: {hex_part:<47}  {ascii_part}")
    return "\n".join(lines)
