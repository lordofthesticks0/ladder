"""Easycon FX3UE memory map, E00 byte-address calculation, and device parser."""

from __future__ import annotations

import re
from dataclasses import dataclass

from openplc.core.driver import PlcProtocolError
from openplc.core.models import MemoryDataType


@dataclass(frozen=True)
class Fx3uAreaSpec:
    """Definition of an Easycon FX3UE memory area and its E00 protocol mapping."""

    canonical_name: str
    data_type: MemoryDataType
    e00_base: int
    min_address: int
    max_address: int
    stride_bytes: int = 2
    octal: bool = False
    read_only: bool = False
    description: str = ""

    @property
    def max_word_address(self) -> int:
        if self.data_type == MemoryDataType.BIT:
            count = self.max_address - self.min_address + 1
            return (count + 15) // 16 - 1
        return self.max_address


FX3U_AREAS: dict[str, Fx3uAreaSpec] = {
    "D": Fx3uAreaSpec(
        canonical_name="D",
        data_type=MemoryDataType.WORD,
        e00_base=0x4000,
        min_address=0,
        max_address=7999,
        stride_bytes=2,
        description="Data registers D0..D7999 (16-bit LE)",
    ),
    "SD": Fx3uAreaSpec(
        canonical_name="SD",
        data_type=MemoryDataType.WORD,
        e00_base=0x8000,
        min_address=8000,
        max_address=8511,
        stride_bytes=2,
        description="Special data registers D8000..D8511 (16-bit LE)",
    ),
    "T": Fx3uAreaSpec(
        canonical_name="T",
        data_type=MemoryDataType.WORD,
        e00_base=0x0800,
        min_address=0,
        max_address=255,
        stride_bytes=2,
        description="Timer current values T0..T255 (16-bit LE)",
    ),
    "C": Fx3uAreaSpec(
        canonical_name="C",
        data_type=MemoryDataType.WORD,
        e00_base=0x0A00,
        min_address=0,
        max_address=199,
        stride_bytes=2,
        description="16-bit counter current values C0..C199",
    ),
    "C32": Fx3uAreaSpec(
        canonical_name="C32",
        data_type=MemoryDataType.DWORD,
        e00_base=0x0C00,
        min_address=200,
        max_address=255,
        stride_bytes=4,
        description="32-bit bidirectional / high-speed counter current values C200..C255",
    ),
    "M": Fx3uAreaSpec(
        canonical_name="M",
        data_type=MemoryDataType.BIT,
        e00_base=0x8800,
        min_address=0,
        max_address=7679,
        stride_bytes=2,
        description="Auxiliary relays M0..M7679 (bit-packed, 8 bits/byte)",
    ),
    "SM": Fx3uAreaSpec(
        canonical_name="SM",
        data_type=MemoryDataType.BIT,
        e00_base=0x8C00,
        min_address=8000,
        max_address=8511,
        stride_bytes=2,
        description="Special auxiliary relays M8000..M8511 (bit-packed, 8 bits/byte)",
    ),
    "Y": Fx3uAreaSpec(
        canonical_name="Y",
        data_type=MemoryDataType.BIT,
        e00_base=0x8BC0,
        min_address=0,
        max_address=255,
        stride_bytes=2,
        octal=True,
        description="Outputs Y000..Y377 octal (256 points, hardware Y000..Y077)",
    ),
    "X": Fx3uAreaSpec(
        canonical_name="X",
        data_type=MemoryDataType.BIT,
        e00_base=0x8CA0,
        min_address=0,
        max_address=255,
        stride_bytes=2,
        octal=True,
        read_only=True,
        description="Inputs X000..X377 octal (256 points, hardware X000..X077, read-only)",
    ),
    "S": Fx3uAreaSpec(
        canonical_name="S",
        data_type=MemoryDataType.BIT,
        e00_base=0x8CE0,
        min_address=0,
        max_address=4095,
        stride_bytes=2,
        description="State relays S0..S4095",
    ),
    "CC": Fx3uAreaSpec(
        canonical_name="CC",
        data_type=MemoryDataType.BIT,
        e00_base=0x92E0,
        min_address=0,
        max_address=255,
        stride_bytes=2,
        description="Counter completion / contact flags C0..C255",
    ),
}

AREA_ALIASES: dict[str, str] = {
    "D": "D",
    "DM": "D",
    "SD": "SD",
    "D8000": "SD",
    "T": "T",
    "TIM": "T",
    "C": "C",
    "CNT": "C",
    "C32": "C32",
    "HSC": "C32",
    "M": "M",
    "SM": "SM",
    "M8000": "SM",
    "Y": "Y",
    "X": "X",
    "S": "S",
    "CC": "CC",
}

_DEVICE_RE = re.compile(r"^\s*([A-Za-z]+)\s*([0-9]+)\s*$")


def resolve_fx3u_area(area: str) -> Fx3uAreaSpec:
    """Resolve an FX3U area name or alias (e.g., 'D', 'SD', 'C32', 'M', 'X') to Fx3uAreaSpec."""
    key = area.strip().upper()
    canonical = AREA_ALIASES.get(key)
    if canonical is None:
        supported = ", ".join(sorted(FX3U_AREAS))
        raise PlcProtocolError(f"Unsupported Easycon FX3UE area '{area}'. Supported: {supported}")
    return FX3U_AREAS[canonical]


def _resolve_routed_area(area: str, address: int, count: int) -> Fx3uAreaSpec:
    """Resolve area and handle D->SD (8000..8511) and C->C32 (200..255) routing."""
    spec = resolve_fx3u_area(area)
    if spec.canonical_name == "D" and address >= 8000:
        return FX3U_AREAS["SD"]
    if spec.canonical_name == "C" and address >= 200:
        return FX3U_AREAS["C32"]
    return spec


def parse_device_address(device: str) -> tuple[str, int]:
    """Parse an FX3U device token like 'X004', 'Y010', 'M8000', 'D840', 'C235' -> (area, index)."""
    match = _DEVICE_RE.match(device)
    if match is None:
        raise PlcProtocolError(f"Invalid FX3U device address '{device}'.")
    prefix = match.group(1).upper()
    num_text = match.group(2)

    if prefix in ("X", "Y"):
        try:
            index = int(num_text, 8)
        except ValueError as exc:
            raise PlcProtocolError(
                f"Invalid octal index in device '{device}' (X/Y use octal 000..377)."
            ) from exc
        spec = resolve_fx3u_area(prefix)
        if index < spec.min_address or index > spec.max_address:
            raise PlcProtocolError(
                f"Device {device} out of range [{prefix}000..{prefix}377 octal]."
            )
        return prefix, index

    index = int(num_text, 10)
    spec = _resolve_routed_area(prefix, index, 1)
    if spec.canonical_name == "M" and index >= 8000:
        spec = FX3U_AREAS["SM"]
    if index < spec.min_address or index > spec.max_address:
        raise PlcProtocolError(
            f"Device {device} out of range [{spec.min_address}..{spec.max_address}] for {spec.canonical_name}."
        )
    return spec.canonical_name, index


def compute_e00_word_address(
    area: str,
    address: int,
    count: int = 1,
    *,
    for_write: bool = False,
) -> tuple[Fx3uAreaSpec, int, int]:
    """Validate word-level access and return (Fx3uAreaSpec, e00_byte_addr, num_bytes)."""
    if count < 1:
        raise PlcProtocolError(f"Count must be >= 1, got {count}.")

    spec = _resolve_routed_area(area, address, count)
    if for_write and spec.read_only:
        raise PlcProtocolError(f"Area {spec.canonical_name} is read-only and cannot be written.")

    if spec.data_type == MemoryDataType.BIT:
        max_word = spec.max_word_address
        if address < 0 or address > max_word:
            raise PlcProtocolError(
                f"Word address {spec.canonical_name} {address} out of range [0..{max_word}]."
            )
        if address + count - 1 > max_word:
            raise PlcProtocolError(
                f"Range {spec.canonical_name} {address}..{address + count - 1} exceeds limit ({max_word})."
            )
        byte_addr = spec.e00_base + address * 2
        return spec, byte_addr, count * 2

    if address < spec.min_address or address > spec.max_address:
        raise PlcProtocolError(
            f"Address {spec.canonical_name} {address} out of range "
            f"[{spec.min_address}..{spec.max_address}]."
        )
    if address + count - 1 > spec.max_address:
        raise PlcProtocolError(
            f"Range {spec.canonical_name} {address}..{address + count - 1} exceeds limit ({spec.max_address})."
        )

    byte_addr = spec.e00_base + (address - spec.min_address) * spec.stride_bytes
    return spec, byte_addr, count * spec.stride_bytes


def compute_e00_bit_address(
    area: str,
    bit_index: int,
    *,
    for_write: bool = False,
) -> tuple[Fx3uAreaSpec, int, int]:
    """Validate single-bit access and return (Fx3uAreaSpec, e00_byte_addr, bit_in_byte)."""
    spec = resolve_fx3u_area(area)
    if spec.canonical_name == "M" and 8000 <= bit_index <= 8511:
        spec = FX3U_AREAS["SM"]

    if spec.data_type != MemoryDataType.BIT:
        raise PlcProtocolError(
            f"Area {spec.canonical_name} is word-addressed and does not support bit-level access."
        )
    if for_write and spec.read_only:
        raise PlcProtocolError(f"Area {spec.canonical_name} is read-only and cannot be written.")
    if bit_index < spec.min_address or bit_index > spec.max_address:
        raise PlcProtocolError(
            f"Bit index {spec.canonical_name}{bit_index} out of range "
            f"[{spec.min_address}..{spec.max_address}]."
        )

    offset = bit_index - spec.min_address
    return spec, spec.e00_base + (offset // 8), offset % 8
