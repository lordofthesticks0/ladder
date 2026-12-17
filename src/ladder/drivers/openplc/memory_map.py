"""OpenPLC IEC 61131-3 <-> Modbus register/coil mapping and hardware-agnostic raw Modbus areas."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from ladder.core.driver import PlcProtocolError
from ladder.core.models import MemoryDataType


@dataclass(frozen=True)
class OpenPlcAreaSpec:
    """Definition of an OpenPLC / generic Modbus memory area."""

    canonical_name: str
    modbus_table: Literal["coil", "discrete_input", "input_register", "holding_register"]
    data_type: MemoryDataType
    base_offset: int
    min_address: int
    max_address: int
    writable: bool = True
    bit_addressable: bool = False
    word_multiplier: int = 1
    description: str = ""


OPENPLC_AREAS: dict[str, OpenPlcAreaSpec] = {
    "COIL": OpenPlcAreaSpec(
        canonical_name="COIL",
        modbus_table="coil",
        data_type=MemoryDataType.BIT,
        base_offset=0,
        min_address=0,
        max_address=65535,
        writable=True,
        bit_addressable=True,
        description="Raw Modbus Coils (FC 01/05/15) or OpenPLC %QX<byte>.<bit> (coil = byte*8 + bit)",
    ),
    "QX": OpenPlcAreaSpec(
        canonical_name="QX",
        modbus_table="coil",
        data_type=MemoryDataType.BIT,
        base_offset=0,
        min_address=0,
        max_address=8191,
        writable=True,
        bit_addressable=True,
        description="OpenPLC Digital Outputs %QX<byte>.<bit> -> Modbus Coils",
    ),
    "DI": OpenPlcAreaSpec(
        canonical_name="DI",
        modbus_table="discrete_input",
        data_type=MemoryDataType.BIT,
        base_offset=0,
        min_address=0,
        max_address=65535,
        writable=False,
        bit_addressable=True,
        description="Raw Modbus Discrete Inputs (FC 02, read-only) or OpenPLC %IX<byte>.<bit>",
    ),
    "IX": OpenPlcAreaSpec(
        canonical_name="IX",
        modbus_table="discrete_input",
        data_type=MemoryDataType.BIT,
        base_offset=0,
        min_address=0,
        max_address=8191,
        writable=False,
        bit_addressable=True,
        description="OpenPLC Digital Inputs %IX<byte>.<bit> -> Modbus Discrete Inputs (read-only)",
    ),
    "IR": OpenPlcAreaSpec(
        canonical_name="IR",
        modbus_table="input_register",
        data_type=MemoryDataType.WORD,
        base_offset=0,
        min_address=0,
        max_address=65535,
        writable=False,
        bit_addressable=False,
        description="Raw Modbus Input Registers (FC 04, read-only)",
    ),
    "IW": OpenPlcAreaSpec(
        canonical_name="IW",
        modbus_table="input_register",
        data_type=MemoryDataType.WORD,
        base_offset=0,
        min_address=0,
        max_address=1023,
        writable=False,
        bit_addressable=False,
        description="OpenPLC Analog Inputs %IW<n> -> Modbus Input Registers 0..1023 (read-only)",
    ),
    "QW": OpenPlcAreaSpec(
        canonical_name="QW",
        modbus_table="holding_register",
        data_type=MemoryDataType.WORD,
        base_offset=0,
        min_address=0,
        max_address=1023,
        writable=True,
        bit_addressable=True,
        description="OpenPLC Analog Outputs %QW<n> -> Modbus Holding Registers 0..1023",
    ),
    "MW": OpenPlcAreaSpec(
        canonical_name="MW",
        modbus_table="holding_register",
        data_type=MemoryDataType.WORD,
        base_offset=1024,
        min_address=0,
        max_address=1023,
        writable=True,
        bit_addressable=True,
        description="OpenPLC Memory Words %MW<n> -> Modbus Holding Registers 1024..2047",
    ),
    "MD": OpenPlcAreaSpec(
        canonical_name="MD",
        modbus_table="holding_register",
        data_type=MemoryDataType.DWORD,
        base_offset=2048,
        min_address=0,
        max_address=1023,
        writable=True,
        bit_addressable=False,
        word_multiplier=2,
        description="OpenPLC Memory Double Words %MD<n> -> Holding Registers 2048 + 2*n",
    ),
    "HR": OpenPlcAreaSpec(
        canonical_name="HR",
        modbus_table="holding_register",
        data_type=MemoryDataType.WORD,
        base_offset=0,
        min_address=0,
        max_address=65535,
        writable=True,
        bit_addressable=True,
        description="Raw hardware-agnostic Modbus Holding Registers 0..65535 (FC 03/06/16)",
    ),
}

AREA_ALIASES: dict[str, str] = {
    "COIL": "COIL",
    "COILS": "COIL",
    "0X": "COIL",
    "QX": "QX",
    "%QX": "QX",
    "DI": "DI",
    "1X": "DI",
    "IX": "IX",
    "%IX": "IX",
    "IR": "IR",
    "3X": "IR",
    "IW": "IW",
    "%IW": "IW",
    "QW": "QW",
    "%QW": "QW",
    "MW": "MW",
    "%MW": "MW",
    "MD": "MD",
    "%MD": "MD",
    "HR": "HR",
    "4X": "HR",
    "HOLDING": "HR",
}

_IEC_BIT_RE = re.compile(r"^\s*%?(QX|IX)\s*(\d+)\.(\d+)\s*$", re.IGNORECASE)
_IEC_WORD_RE = re.compile(r"^\s*%?(QW|IW|MW|MD)\s*(\d+)\s*$", re.IGNORECASE)
_RAW_MODBUS_RE = re.compile(r"^\s*(COIL|DI|IR|HR)\s*[:\s]\s*(\d+)(?:\.(\d+))?\s*$", re.IGNORECASE)


def resolve_openplc_area(area: str) -> OpenPlcAreaSpec:
    """Resolve an OpenPLC IEC area or raw Modbus table name."""
    key = area.strip().upper()
    canonical = AREA_ALIASES.get(key)
    if canonical is None:
        supported = ", ".join(sorted(OPENPLC_AREAS))
        raise PlcProtocolError(f"Unsupported OpenPLC/Modbus area '{area}'. Supported: {supported}")
    return OPENPLC_AREAS[canonical]


def resolve_modbus_word_range(
    area: str,
    address: int,
    count: int = 1,
    *,
    for_write: bool = False,
) -> tuple[OpenPlcAreaSpec, int, int]:
    """Validate word/bit-packed read or write range and return (spec, modbus_start_addr, reg_or_bit_count)."""
    if count < 1:
        raise PlcProtocolError(f"Count must be >= 1, got {count}.")
    spec = resolve_openplc_area(area)
    if for_write and not spec.writable:
        raise PlcProtocolError(f"Area {spec.canonical_name} is read-only and cannot be written.")
    if address < spec.min_address or address > spec.max_address:
        raise PlcProtocolError(
            f"Address {spec.canonical_name} {address} out of range [{spec.min_address}..{spec.max_address}]."
        )
    if address + count - 1 > spec.max_address:
        raise PlcProtocolError(
            f"Range {spec.canonical_name} {address}..{address + count - 1} exceeds limit {spec.max_address}."
        )

    if spec.canonical_name in ("QX", "IX"):
        modbus_start = address * 8
        total_items = count * 8
        return spec, modbus_start, total_items

    modbus_start = spec.base_offset + address * spec.word_multiplier
    total_items = count * spec.word_multiplier
    return spec, modbus_start, total_items


def resolve_modbus_bit_address(
    area: str,
    word: int,
    bit: int,
    *,
    for_write: bool = False,
) -> tuple[OpenPlcAreaSpec, int, int | None]:
    """Resolve bit access -> (spec, modbus_address, bit_in_word_or_None).

    For bit tables (`COIL`, `DI`, `QX`, `IX`), returns `bit_in_word=None` and the direct coil/DI index:
    - `QX`/`IX`: `word` is byte index and `bit` is `0..7` -> `word * 8 + bit`.
    - `COIL`/`DI`: `word * 16 + bit` (or `word=0, bit=coil_idx` when `bit < 16`, or `bit >= 0` directly via `word*16+bit`).
    For register tables (`QW`, `MW`, `HR`), returns `(spec, modbus_register, bit)` with `bit in 0..15`.
    """
    spec = resolve_openplc_area(area)
    if for_write and not spec.writable:
        raise PlcProtocolError(f"Area {spec.canonical_name} is read-only and cannot be written.")
    if not spec.bit_addressable:
        raise PlcProtocolError(f"Area {spec.canonical_name} does not support bit-level access.")
    if word < 0:
        raise PlcProtocolError(f"Word/byte index must be >= 0, got {word}.")

    if spec.canonical_name in ("QX", "IX"):
        if bit < 0 or bit > 7:
            raise PlcProtocolError(f"IEC bit offset for {spec.canonical_name} must be in 0..7, got {bit}.")
        if word > spec.max_address:
            raise PlcProtocolError(
                f"IEC byte index {word} out of range [0..{spec.max_address}] for {spec.canonical_name}."
            )
        return spec, word * 8 + bit, None

    if spec.modbus_table in ("coil", "discrete_input"):
        if bit < 0 or bit > 15:
            raise PlcProtocolError(f"Bit offset must be in 0..15, got {bit}.")
        coil_addr = word * 16 + bit
        if coil_addr > spec.max_address:
            raise PlcProtocolError(f"Modbus bit address {coil_addr} exceeds {spec.max_address}.")
        return spec, coil_addr, None

    if bit < 0 or bit > 15:
        raise PlcProtocolError(f"Register bit offset must be in 0..15, got {bit}.")
    if word < spec.min_address or word > spec.max_address:
        raise PlcProtocolError(f"Address {spec.canonical_name} {word} out of range [{spec.min_address}..{spec.max_address}].")
    return spec, spec.base_offset + word, bit


def parse_openplc_operand(token: str) -> tuple[str, int, int | None]:
    """Parse an OpenPLC/Modbus operand token into `(area, word_or_byte, bit_or_None)`.

    Examples:
    - `%QX0.3` -> `("QX", 0, 3)`
    - `%IX1.0` -> `("IX", 1, 0)`
    - `%MW10`  -> `("MW", 10, None)`
    - `COIL:5` -> `("COIL", 0, 5)`
    - `HR:100.2` -> `("HR", 100, 2)`
    """
    m = _IEC_BIT_RE.match(token)
    if m:
        area = m.group(1).upper()
        byte_idx = int(m.group(2), 10)
        bit_idx = int(m.group(3), 10)
        if not (0 <= bit_idx <= 7):
            raise PlcProtocolError(f"IEC bit index must be 0..7 in {token!r}.")
        return area, byte_idx, bit_idx

    m = _IEC_WORD_RE.match(token)
    if m:
        return m.group(1).upper(), int(m.group(2), 10), None

    m = _RAW_MODBUS_RE.match(token)
    if m:
        area = m.group(1).upper()
        addr = int(m.group(2), 10)
        bit_opt = int(m.group(3), 10) if m.group(3) is not None else None
        if area in ("COIL", "DI") and bit_opt is None:
            return area, addr // 16, addr % 16
        return area, addr, bit_opt

    raise PlcProtocolError(
        f"Unsupported OpenPLC/Modbus operand {token!r}. "
        "Examples: %QX0.0, %IX0.0, %MW0, %QW0, %IW0, COIL:0, DI:0, HR:0."
    )
