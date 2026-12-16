"""USB framing wrappers and read-only probe plans for Omron SYSMAC USB devices."""

from __future__ import annotations

from dataclasses import dataclass

from openplc.core.driver import PlcProtocolError
from openplc.drivers.omron.fins import FinsHeader, build_controller_data_read


def compute_sum16_be(data: bytes) -> bytes:
    """Compute a 16-bit big-endian byte sum checksum."""
    checksum = sum(data) & 0xFFFF
    return checksum.to_bytes(2, "big")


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
    """Omron 0xAB USB tunnel framing profile.

    Supports length-prefixed `0xAB` envelope variants observed/used on Omron
    SYSMAC USB interfaces, with optional 16-bit big-endian checksum trailing bytes.
    """

    name: str = "ab_len16_be"
    magic: int = 0xAB
    sub_header: int = 0x00
    length_endian: str = "big"
    length_bytes: int = 2
    use_checksum: bool = False

    def wrap(self, fins_payload: bytes) -> bytes:
        if not fins_payload:
            raise PlcProtocolError("Cannot wrap empty FINS payload.")

        if self.length_bytes == 1:
            if len(fins_payload) > 0xFF:
                raise PlcProtocolError("Payload exceeds 1-byte length field.")
            header = bytes((self.magic, len(fins_payload)))
        elif self.length_bytes == 2:
            endian = "big" if self.length_endian == "big" else "little"
            header = bytes((self.magic, self.sub_header)) + len(fins_payload).to_bytes(2, endian)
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

        payload_end = payload_start + declared_len
        if len(usb_packet) < payload_end:
            raise PlcProtocolError(
                f"Truncated '{self.name}' USB frame: declared {declared_len} payload bytes, "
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
class RawFinsFraming(UsbFraming):
    """Direct FINS passthrough with no outer USB wrapper."""

    name: str = "raw_fins"

    def wrap(self, fins_payload: bytes) -> bytes:
        return fins_payload

    def unwrap(self, usb_packet: bytes) -> bytes:
        return usb_packet


DEFAULT_PROBE_PROFILES: tuple[UsbFraming, ...] = (
    OmronAbFraming(name="ab_len16_be", length_bytes=2, length_endian="big", use_checksum=False),
    OmronAbFraming(name="ab_len16_be_csum", length_bytes=2, length_endian="big", use_checksum=True),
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
