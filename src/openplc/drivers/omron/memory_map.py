"""Omron CP1E-E20SDR-A memory map, FINS area codes, and bounds validation."""

from __future__ import annotations

from dataclasses import dataclass

from openplc.core.driver import PlcProtocolError


@dataclass(frozen=True)
class AreaSpec:
    """Definition of an Omron PLC memory area and its FINS addressing codes."""

    canonical_name: str
    word_code: int
    bit_code: int | None
    min_address: int
    max_address: int
    bit_addressable: bool
    read_only: bool = False
    description: str = ""


CP1E_E20_AREAS: dict[str, AreaSpec] = {
    "CIO": AreaSpec(
        canonical_name="CIO",
        word_code=0xB0,
        bit_code=0x30,
        min_address=0,
        max_address=6143,
        bit_addressable=True,
        description="Core I/O area (CP1E-E20SDR-A: inputs CIO 0.00-0.11, relay outputs CIO 100.00-100.07)",
    ),
    "WR": AreaSpec(
        canonical_name="WR",
        word_code=0xB1,
        bit_code=0x31,
        min_address=0,
        max_address=99,
        bit_addressable=True,
        description="Work Area (W0-W99)",
    ),
    "HR": AreaSpec(
        canonical_name="HR",
        word_code=0xB2,
        bit_code=0x32,
        min_address=0,
        max_address=49,
        bit_addressable=True,
        description="Holding Relay Area (H0-H49, battery-backed/retained)",
    ),
    "AR": AreaSpec(
        canonical_name="AR",
        word_code=0xB3,
        bit_code=0x33,
        min_address=0,
        max_address=753,
        bit_addressable=True,
        description="Auxiliary Area (A0-A753, system status & control flags)",
    ),
    "DM": AreaSpec(
        canonical_name="DM",
        word_code=0x82,
        bit_code=0x02,
        min_address=0,
        max_address=2047,
        bit_addressable=True,
        description="Data Memory Area (D0-D2047)",
    ),
    "TIM": AreaSpec(
        canonical_name="TIM",
        word_code=0x89,
        bit_code=0x09,
        min_address=0,
        max_address=255,
        bit_addressable=True,
        description="Timer Present Value (0x89) / Completion Flag (0x09)",
    ),
    "CNT": AreaSpec(
        canonical_name="CNT",
        word_code=0x89,
        bit_code=0x09,
        min_address=0,
        max_address=255,
        bit_addressable=True,
        description="Counter Present Value (0x89) / Completion Flag (0x09)",
    ),
}

AREA_ALIASES: dict[str, str] = {
    "CIO": "CIO",
    "IO": "CIO",
    "IR": "CIO",
    "WR": "WR",
    "W": "WR",
    "HR": "HR",
    "H": "HR",
    "AR": "AR",
    "A": "AR",
    "DM": "DM",
    "D": "DM",
    "TIM": "TIM",
    "T": "TIM",
    "CNT": "CNT",
    "C": "CNT",
}


def resolve_area(area: str) -> AreaSpec:
    """Resolve an area name or alias (e.g., 'D', 'DM', 'CIO', 'W') to an AreaSpec."""
    key = area.strip().upper()
    canonical = AREA_ALIASES.get(key)
    if canonical is None:
        supported = ", ".join(sorted(CP1E_E20_AREAS))
        raise PlcProtocolError(f"Unsupported Omron memory area '{area}'. Supported areas: {supported}")
    return CP1E_E20_AREAS[canonical]


def validate_cp1e_address(
    area: str,
    address: int,
    count: int = 1,
    bit: int | None = None,
    *,
    is_bit: bool = False,
) -> tuple[AreaSpec, int]:
    """Validate CP1E-E20SDR-A memory bounds and return (AreaSpec, FINS area code)."""
    spec = resolve_area(area)

    if count < 1:
        raise PlcProtocolError(f"Count must be >= 1, got {count}.")
    if address < spec.min_address or address > spec.max_address:
        raise PlcProtocolError(
            f"Address {spec.canonical_name} {address} out of range "
            f"[{spec.min_address}..{spec.max_address}] for CP1E-E20SDR-A."
        )
    if address + count - 1 > spec.max_address:
        raise PlcProtocolError(
            f"Range {spec.canonical_name} {address}..{address + count - 1} exceeds "
            f"CP1E-E20SDR-A limit ({spec.max_address})."
        )

    if is_bit:
        if not spec.bit_addressable or spec.bit_code is None:
            raise PlcProtocolError(f"Area {spec.canonical_name} does not support bit-level access.")
        if bit is None or bit < 0 or bit > 15:
            raise PlcProtocolError(f"Bit offset must be in 0..15, got {bit}.")
        return spec, spec.bit_code

    if bit is not None and bit != 0:
        raise PlcProtocolError("Word-level access requires bit=None or bit=0.")
    return spec, spec.word_code
