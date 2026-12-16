"""USB framing wrappers and read-only probe plans for Omron SYSMAC USB devices."""

from __future__ import annotations

from dataclasses import dataclass

from openplc.core.driver import PlcProtocolError
from openplc.drivers.omron.fins import (
    FinsHeader,
    build_controller_data_read,
    build_controller_status_read,
)


def compute_sum16_be(data: bytes) -> bytes:
    """Compute a 16-bit big-endian byte sum checksum."""
    checksum = sum(data) & 0xFFFF
    return checksum.to_bytes(2, "big")


def compute_sum16_le(data: bytes) -> bytes:
    """Compute a 16-bit little-endian byte sum checksum."""
    checksum = sum(data) & 0xFFFF
    return checksum.to_bytes(2, "little")


def compute_host_link_fcs(body: str) -> str:
    """Compute the 2-char uppercase hex XOR FCS for an ASCII Host Link frame."""
    fcs = 0
    for ch in body.encode("ascii"):
        fcs ^= ch
    return f"{fcs:02X}"


def build_host_link_command(body: str) -> bytes:
    """Build a complete ASCII Host Link frame ending with `<FCS>*\\r`."""
    if not body.startswith("@"):
        body = "@" + body
    return f"{body}{compute_host_link_fcs(body)}*\r".encode("ascii")


def format_hex_dump(data: bytes, bytes_per_line: int = 16) -> str:
    """Format raw bytes into an annotated hex + ASCII dump for capture logs."""
    lines: list[str] = []
    for offset in range(0, len(data), bytes_per_line):
        chunk = data[offset : offset + bytes_per_line]
        hex_part = " ".join(f"{b:02x}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        lines.append(f"{offset:04x}: {hex_part:<{bytes_per_line * 3}}  {ascii_part}")
    return "\n".join(lines)


class UsbFraming:
    """Base interface for wrapping/unwrapping FINS payloads on Omron USB bulk endpoints."""

    name: str = "base"

    def wrap(self, fins_payload: bytes) -> bytes:
        raise NotImplementedError

    def unwrap(self, usb_packet: bytes) -> bytes:
        raise NotImplementedError


@dataclass(frozen=True)
class OmronAbFraming(UsbFraming):
    """Omron 0xAB 4-byte USB tunnel framing profile (`AB 00 <len16> <payload>`)."""

    name: str = "ab_len16_be"
    magic: int = 0xAB
    sub_header: int = 0x00
    length_endian: str = "big"
    length_bytes: int = 2
    use_checksum: bool = False
    length_includes_checksum: bool = False

    def wrap(self, fins_payload: bytes) -> bytes:
        if not fins_payload:
            raise PlcProtocolError("Cannot wrap empty FINS payload.")

        extra_len = 2 if (self.use_checksum and self.length_includes_checksum) else 0
        encoded_len = len(fins_payload) + extra_len

        if self.length_bytes == 1:
            if encoded_len > 0xFF:
                raise PlcProtocolError("Payload exceeds 1-byte length field.")
            header = bytes((self.magic, encoded_len))
        elif self.length_bytes == 2:
            endian = "big" if self.length_endian == "big" else "little"
            header = bytes((self.magic, self.sub_header)) + encoded_len.to_bytes(2, endian)
        else:
            raise PlcProtocolError(f"Unsupported length_bytes: {self.length_bytes}")

        frame = header + fins_payload
        if self.use_checksum:
            frame += compute_sum16_be(frame)
        return frame

    def unwrap(self, usb_packet: bytes) -> bytes:
        min_len = 2 if self.length_bytes == 1 else 4
        if len(usb_packet) < min_len:
            raise PlcProtocolError(
                f"USB packet too short for '{self.name}' framing ({len(usb_packet)} bytes)."
            )
        if usb_packet[0] != self.magic:
            raise PlcProtocolError(
                f"Expected Omron USB magic 0x{self.magic:02X}, got 0x{usb_packet[0]:02X}."
            )

        if self.length_bytes == 1:
            declared_len = usb_packet[1]
            payload_start = 2
        else:
            endian = "big" if self.length_endian == "big" else "little"
            declared_len = int.from_bytes(usb_packet[2:4], endian)
            payload_start = 4

        if self.use_checksum and self.length_includes_checksum:
            if declared_len < 2:
                raise PlcProtocolError(
                    f"Declared length {declared_len} too small to include 2-byte checksum."
                )
            payload_end = payload_start + declared_len - 2
        else:
            payload_end = payload_start + declared_len

        if len(usb_packet) < payload_end:
            raise PlcProtocolError(
                f"Truncated '{self.name}' USB frame: declared {declared_len} bytes, "
                f"received {len(usb_packet) - payload_start}."
            )

        if self.use_checksum:
            if len(usb_packet) < payload_end + 2:
                raise PlcProtocolError("Missing 2-byte checksum on USB response frame.")
            expected_csum = compute_sum16_be(usb_packet[:payload_end])
            actual_csum = usb_packet[payload_end : payload_end + 2]
            if actual_csum != expected_csum:
                raise PlcProtocolError(
                    f"USB frame checksum mismatch: expected {expected_csum.hex()}, got {actual_csum.hex()}."
                )

        return usb_packet[payload_start:payload_end]


@dataclass(frozen=True)
class OmronToolbusFraming(UsbFraming):
    """Omron Toolbus 3-byte header (`AB <len16_be> <FINS> <sum16>`)."""

    name: str = "toolbus_len_p2_sum16_be_all"
    magic: int = 0xAB
    length_offset: int = 2
    checksum_mode: str = "sum16_be_all"

    def _compute_checksum(self, frame_without_csum: bytes, payload: bytes) -> bytes:
        if self.checksum_mode == "sum16_be_all":
            return compute_sum16_be(frame_without_csum)
        if self.checksum_mode == "sum16_be_no_magic":
            return compute_sum16_be(frame_without_csum[1:])
        if self.checksum_mode == "sum16_be_payload":
            return compute_sum16_be(payload)
        if self.checksum_mode == "sum16_le_all":
            return compute_sum16_le(frame_without_csum)
        if self.checksum_mode == "none":
            return b""
        raise PlcProtocolError(f"Unsupported Toolbus checksum_mode: {self.checksum_mode}")

    def wrap(self, fins_payload: bytes) -> bytes:
        if not fins_payload:
            raise PlcProtocolError("Cannot wrap empty FINS payload.")
        encoded_len = len(fins_payload) + self.length_offset
        header = bytes((self.magic,)) + encoded_len.to_bytes(2, "big")
        frame = header + fins_payload
        return frame + self._compute_checksum(frame, fins_payload)

    def unwrap(self, usb_packet: bytes) -> bytes:
        if len(usb_packet) < 5:
            raise PlcProtocolError(
                f"USB packet too short for Toolbus '{self.name}' ({len(usb_packet)} bytes)."
            )
        if usb_packet[0] != self.magic:
            raise PlcProtocolError(
                f"Expected Toolbus magic 0x{self.magic:02X}, got 0x{usb_packet[0]:02X}."
            )
        declared_len = int.from_bytes(usb_packet[1:3], "big")
        payload_len = declared_len - self.length_offset
        if payload_len < 1:
            raise PlcProtocolError(
                f"Invalid Toolbus declared_len={declared_len} for offset={self.length_offset}."
            )
        payload_end = 3 + payload_len
        if len(usb_packet) < payload_end:
            raise PlcProtocolError(
                f"Truncated Toolbus frame: expected payload_end={payload_end}, got {len(usb_packet)}."
            )
        payload = usb_packet[3:payload_end]
        if self.checksum_mode != "none":
            if len(usb_packet) < payload_end + 2:
                raise PlcProtocolError("Missing 2-byte Toolbus checksum.")
            expected_csum = self._compute_checksum(usb_packet[:payload_end], payload)
            actual_csum = usb_packet[payload_end : payload_end + 2]
            if actual_csum != expected_csum:
                raise PlcProtocolError(
                    f"Toolbus checksum mismatch: expected {expected_csum.hex()}, got {actual_csum.hex()}."
                )
        return payload


@dataclass(frozen=True)
class HostLinkFraming(UsbFraming):
    """Omron ASCII Host Link (`@00FA...<FCS>*\\r`) framing."""

    name: str = "host_link_fa"
    unit_no: str = "00"
    response_wait: str = "0"

    def wrap(self, fins_payload: bytes) -> bytes:
        if len(fins_payload) < 12:
            raise PlcProtocolError("Host Link FINS wrap requires at least 12 FINS bytes.")
        icf = f"{fins_payload[0]:02X}"
        da2 = f"{fins_payload[5]:02X}"
        sa2 = f"{fins_payload[8]:02X}"
        sid = f"{fins_payload[9]:02X}"
        cmd_hex = fins_payload[10:].hex().upper()
        body = f"@{self.unit_no}FA{self.response_wait}{icf}{da2}{sa2}{sid}{cmd_hex}"
        return build_host_link_command(body)

    def unwrap(self, usb_packet: bytes) -> bytes:
        text = usb_packet.decode("ascii", errors="replace").strip("\r\n")
        if not text.startswith("@") or "*" not in text:
            raise PlcProtocolError(f"Not a valid Host Link frame: {text!r}")
        star_idx = text.rfind("*")
        if star_idx < 3:
            raise PlcProtocolError(f"Malformed Host Link frame: {text!r}")
        body = text[: star_idx - 2]
        fcs_actual = text[star_idx - 2 : star_idx].upper()
        fcs_expected = compute_host_link_fcs(body)
        if fcs_actual != fcs_expected:
            raise PlcProtocolError(
                f"Host Link FCS mismatch: expected {fcs_expected}, got {fcs_actual}."
            )
        return body.encode("ascii")


@dataclass(frozen=True)
class LengthPrefixFraming(UsbFraming):
    """Generic binary length-prefixed framing (`len16_be`, `len16_le`, `len32_be`, `len32_le`)."""

    name: str = "len16_be"
    byte_count: int = 2
    endian: str = "big"

    def wrap(self, fins_payload: bytes) -> bytes:
        endian = "big" if self.endian == "big" else "little"
        return len(fins_payload).to_bytes(self.byte_count, endian) + fins_payload

    def unwrap(self, usb_packet: bytes) -> bytes:
        if len(usb_packet) < self.byte_count:
            raise PlcProtocolError("Packet shorter than length prefix.")
        endian = "big" if self.endian == "big" else "little"
        declared = int.from_bytes(usb_packet[: self.byte_count], endian)
        end = self.byte_count + declared
        if len(usb_packet) < end:
            raise PlcProtocolError("Truncated length-prefixed response.")
        return usb_packet[self.byte_count : end]


@dataclass(frozen=True)
class RawFinsFraming(UsbFraming):
    """Direct FINS passthrough with no outer USB wrapper."""

    name: str = "raw_fins"

    def wrap(self, fins_payload: bytes) -> bytes:
        return fins_payload

    def unwrap(self, usb_packet: bytes) -> bytes:
        return usb_packet


DEFAULT_PROBE_PROFILES: tuple[UsbFraming, ...] = (
    OmronToolbusFraming(name="toolbus_p2_sum_all", length_offset=2, checksum_mode="sum16_be_all"),
    OmronAbFraming(name="ab_len16_be", length_bytes=2, length_endian="big", use_checksum=False),
    OmronAbFraming(name="ab_len16_be_csum", length_bytes=2, length_endian="big", use_checksum=True),
    OmronAbFraming(
        name="ab_len16_be_plus2_csum",
        length_bytes=2,
        length_endian="big",
        use_checksum=True,
        length_includes_checksum=True,
    ),
    OmronAbFraming(name="ab_len16_le", length_bytes=2, length_endian="little", use_checksum=False),
    OmronAbFraming(name="ab_len8", length_bytes=1, use_checksum=False),
    RawFinsFraming(),
)


def build_read_only_probe_plan(
    profiles: tuple[UsbFraming, ...] = DEFAULT_PROBE_PROFILES,
    header: FinsHeader | None = None,
) -> list[tuple[UsbFraming, bytes]]:
    """Build safe read-only FINS 05 01 probe frames across candidate USB wrappers."""
    fins_0501 = build_controller_data_read(header=header)
    return [(profile, profile.wrap(fins_0501)) for profile in profiles]


def build_extended_read_only_probe_plan(
    sid_start: int = 1,
) -> list[tuple[str, UsbFraming | None, bytes]]:
    """Build a comprehensive read-only probe plan (Toolbus, Host Link, FINS/TCP, length-prefixed)."""
    plan: list[tuple[str, UsbFraming | None, bytes]] = []
    sid = sid_start

    def next_hdr(sa1: int = 0x00, sa2: int = 0x00) -> FinsHeader:
        nonlocal sid
        hdr = FinsHeader(sa1=sa1, sa2=sa2, sid=sid & 0xFF)
        sid += 1
        return hdr

    # 1. Toolbus 3-byte header: AB <len16_be> <FINS> <csum>
    fins_0501_12 = next_hdr(0x00, 0x00).to_bytes() + b"\x05\x01"
    fins_0501_13 = build_controller_data_read(header=next_hdr(0x00, 0x00))
    fins_0501_fc = next_hdr(0x00, 0xFC).to_bytes() + b"\x05\x01"
    fins_0601_12 = build_controller_status_read(header=next_hdr(0x00, 0x00))

    toolbus_payloads = (
        ("0501_12b", fins_0501_12),
        ("0501_13b", fins_0501_13),
        ("0501_sa2_fc", fins_0501_fc),
        ("0601_12b", fins_0601_12),
    )

    for length_offset in (2, 0, 3, 4, 5):
        for csum_mode in ("sum16_be_all", "sum16_be_no_magic", "sum16_le_all", "none"):
            framing = OmronToolbusFraming(
                name=f"toolbus_off{length_offset}_{csum_mode}",
                length_offset=length_offset,
                checksum_mode=csum_mode,
            )
            for cmd_label, payload in toolbus_payloads:
                plan.append((f"{framing.name}:{cmd_label}", framing, framing.wrap(payload)))

    # 2. ASCII Host Link read-only commands
    for label, hl_body in (
        ("hostlink_ms", "@00MS"),
        ("hostlink_mm", "@00MM"),
        ("hostlink_fa_0501", "@00FA0000000000501"),
        ("hostlink_fa_0601", "@00FA0000000000601"),
    ):
        plan.append((label, HostLinkFraming(name=label), build_host_link_command(hl_body)))

    # 3. FINS/TCP node handshake & length-prefixed FINS 05 01
    fins_tcp_node_req = bytes.fromhex("46494e53 0000000c 00000000 00000000 00000000")
    plan.append(("fins_tcp_node_req", None, fins_tcp_node_req))

    for lp_name, b_cnt, endian in (
        ("len16_be", 2, "big"),
        ("len16_le", 2, "little"),
        ("len32_be", 4, "big"),
        ("len32_le", 4, "little"),
    ):
        lp = LengthPrefixFraming(name=lp_name, byte_count=b_cnt, endian=endian)
        plan.append((f"{lp_name}:0501_12b", lp, lp.wrap(fins_0501_12)))

    return plan
