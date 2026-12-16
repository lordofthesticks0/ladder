"""Omron CP1E User Memory (UM) container parser and ladder instruction inspector."""

from __future__ import annotations

from pydantic import BaseModel, Field

from openplc.core.driver import PlcProtocolError


class UmInstruction(BaseModel):
    """Single 32-bit word decoded from the CP1E User Memory instruction stream."""

    word_index: int
    byte_offset: int
    raw_hex: str
    kind: str  # PROLOGUE, SECTION_INIT, INSTRUCTION, SENTINEL, EPILOGUE, UNKNOWN
    mnemonic: str
    operand: str | None = None
    comment: str | None = None


class UmProgramInfo(BaseModel):
    """Parsed CP1E User Memory metadata, compiled instructions, and ladder text."""

    program_name: str
    total_bytes: int
    total_words: int
    header_word_count: int | None = None
    magic_hex: str
    checksum_a_hex: str
    checksum_b_hex: str
    instructions: list[UmInstruction] = Field(default_factory=list)
    mnemonics: list[str] = Field(default_factory=list)
    ladder_diagram: str = ""
    notes: list[str] = Field(default_factory=list)


def compute_cp1e_um_checksums(words: list[int]) -> tuple[int, int]:
    """Compute CP1E UM header checksum words (w00, w01) from words[3:]."""
    if len(words) < 4:
        raise PlcProtocolError("UM image requires at least 4 32-bit words.")
    total32 = sum(w & 0xFFFFFFFF for w in words[3:]) & 0xFFFFFFFF
    return total32 & 0xFFFF, (total32 >> 16) & 0xFFFF


def verify_cp1e_um_checksums(raw: bytes) -> bool:
    """Verify UM size, 0xA5A55A5A magic, and 32-bit word sum checksum (w01:w00)."""
    if len(raw) < 304 or len(raw) % 4 != 0:
        return False
    words = [int.from_bytes(raw[i : i + 4], "big") for i in range(0, len(raw), 4)]
    if words[2] != 0xA5A55A5A:
        return False
    expected_w00, expected_w01 = compute_cp1e_um_checksums(words)
    return words[0] == expected_w00 and words[1] == expected_w01


def update_cp1e_um_checksums(raw: bytes) -> bytes:
    """Recompute and update w00/w01 checksum words in a CP1E UM binary image."""
    if len(raw) < 304 or len(raw) % 4 != 0:
        raise PlcProtocolError(
            f"Unexpected CP1E UM image size ({len(raw)} bytes; expected >= 304 and multiple of 4)."
        )
    words = [int.from_bytes(raw[i : i + 4], "big") for i in range(0, len(raw), 4)]
    w00, w01 = compute_cp1e_um_checksums(words)
    words[0] = w00
    words[1] = w01
    return b"".join(w.to_bytes(4, "big") for w in words)


def _extract_packed_program_name(words: list[int], start_index: int = 61, max_words: int = 12) -> str:
    """Extract packed 3-ASCII-bytes-per-word string (00 c1 c2 c3) from UM task header."""
    chars: list[str] = []
    for idx in range(start_index, min(len(words), start_index + max_words)):
        w = words[idx]
        if w == 0:
            break
        b1 = (w >> 16) & 0xFF
        b2 = (w >> 8) & 0xFF
        b3 = w & 0xFF
        for ch in (b1, b2, b3):
            if ch == 0:
                return "".join(chars).strip()
            if 32 <= ch <= 126:
                chars.append(chr(ch))
    return "".join(chars).strip() or "UnknownProgram"


def _decode_cio_byte_operand(word: int) -> tuple[str, str]:
    """Decode low 16-bit CIO byte-addressed operand (`0x1800` base) and 3-bit offset."""
    addr = word & 0xFFFF
    byte_offset = addr - 0x1800
    channel = byte_offset // 2
    is_low_byte = (byte_offset % 2) == 1
    bit_in_byte = (word >> 24) & 0x07
    bit_num = bit_in_byte if is_low_byte else (8 + bit_in_byte)
    return f"CIO {channel}.{bit_num:02d}", (
        f"byte_addr=0x{addr:04X}, channel={channel}, "
        f"{'low' if is_low_byte else 'high'}_byte, bit={bit_num:02d}"
    )


def render_ladder_text(instructions: list[UmInstruction]) -> str:
    """Render decoded ladder instructions as a clean ASCII rung diagram."""
    lines: list[str] = []
    rung_contacts: list[str] = []
    rung_coils: list[str] = []

    def flush_rung() -> None:
        if not rung_contacts and not rung_coils:
            return
        left = "--".join(c for c in rung_contacts) if rung_contacts else "---"
        right = "--".join(f"( {o} )" for o in rung_coils) if rung_coils else ""
        if right:
            lines.append(f"|--{left}--{right}--|")
        else:
            lines.append(f"|--{left}--|")
        rung_contacts.clear()
        rung_coils.clear()

    for insn in instructions:
        if insn.kind != "INSTRUCTION":
            continue
        if insn.mnemonic == "LD" and insn.operand:
            if rung_coils:
                flush_rung()
            rung_contacts.append(f"[ {insn.operand} ]")
        elif insn.mnemonic == "LD NOT" and insn.operand:
            if rung_coils:
                flush_rung()
            rung_contacts.append(f"[/ {insn.operand} ]")
        elif insn.mnemonic == "OUT" and insn.operand:
            rung_coils.append(insn.operand)
        elif insn.mnemonic.startswith("END"):
            flush_rung()
            lines.append("|--[ END(001) ]--|")
        else:
            flush_rung()
            label = f"{insn.mnemonic} {insn.operand}".strip()
            lines.append(f"|--[ {label} ]--|")

    flush_rung()
    return "\n".join(lines)


def decode_cp1e_um(raw: bytes) -> UmProgramInfo:
    """Decode a CP1E User Memory (UM) dump read via FINS 03 06."""
    if len(raw) < 304 or len(raw) % 4 != 0:
        raise PlcProtocolError(
            f"Unexpected CP1E UM dump size ({len(raw)} bytes; expected >= 304 and multiple of 4)."
        )

    words = [int.from_bytes(raw[i : i + 4], "big") for i in range(0, len(raw), 4)]
    magic = words[2]
    if magic != 0xA5A55A5A:
        raise PlcProtocolError(
            f"Unexpected UM magic at word 2: 0x{magic:08X} (expected 0xA5A55A5A)."
        )

    header_word_count = words[17] if len(words) > 17 else None
    program_name = _extract_packed_program_name(words)

    code_start = next((i for i, w in enumerate(words) if (w >> 16) == 0xC0DE), None)
    if code_start is None:
        raise PlcProtocolError("Could not locate 0xC0DE compiled code prologue in UM dump.")

    instructions: list[UmInstruction] = []
    mnemonics: list[str] = []
    seen_sentinel = False

    for idx in range(code_start, len(words)):
        w = words[idx]
        op_hi = (w >> 16) & 0xFFFF
        raw_hex = f"0x{w:08X}"
        byte_off = idx * 4

        if op_hi == 0xC0DE:
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="PROLOGUE",
                    mnemonic="TASK_PROLOGUE",
                    comment="Compiled task/program prologue",
                )
            )
            continue

        if op_hi in (0x8214, 0x8294):
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="SECTION_INIT",
                    mnemonic="SECTION_INIT",
                    comment="Task/section initialization word",
                )
            )
            continue

        if w in (0x8014DEAD, 0x8094DEAD):
            seen_sentinel = True
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="SENTINEL",
                    mnemonic="CODE_SENTINEL",
                    comment="End-of-code 0xDEAD marker",
                )
            )
            continue

        if seen_sentinel or op_hi == 0xC05E:
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="EPILOGUE",
                    mnemonic="EPILOGUE",
                    comment="Program trailer word",
                )
            )
            continue

        if w == 0xC09220E0:
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="INSTRUCTION",
                    mnemonic="END(001)",
                    comment="Program END instruction",
                )
            )
            mnemonics.append("END(001)")
            continue

        addr = w & 0xFFFF
        if (op_hi & 0xF8FF) == 0x8081 and 0x1800 <= addr < 0x4800:
            operand, detail = _decode_cio_byte_operand(w)
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="INSTRUCTION",
                    mnemonic="LD",
                    operand=operand,
                    comment=detail,
                )
            )
            mnemonics.append(f"LD {operand}")
            continue

        if (op_hi & 0xF8FF) == 0x8085 and 0x1800 <= addr < 0x4800:
            operand, detail = _decode_cio_byte_operand(w)
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="INSTRUCTION",
                    mnemonic="LD NOT",
                    operand=operand,
                    comment=detail,
                )
            )
            mnemonics.append(f"LD NOT {operand}")
            continue

        if (op_hi & 0xF8FF) == 0xC0C1 and 0x1800 <= addr < 0x4800:
            operand, detail = _decode_cio_byte_operand(w)
            instructions.append(
                UmInstruction(
                    word_index=idx,
                    byte_offset=byte_off,
                    raw_hex=raw_hex,
                    kind="INSTRUCTION",
                    mnemonic="OUT",
                    operand=operand,
                    comment=detail,
                )
            )
            mnemonics.append(f"OUT {operand}")
            continue

        instructions.append(
            UmInstruction(
                word_index=idx,
                byte_offset=byte_off,
                raw_hex=raw_hex,
                kind="UNKNOWN",
                mnemonic="UNKNOWN",
                comment="Unrecognized 32-bit CP1E UM word",
            )
        )
        mnemonics.append(f"UNKNOWN {raw_hex}")

    ladder = render_ladder_text(instructions)
    notes = [
        "CIO bit operands are decoded from the observed CP1E UM byte-addressed CIO base 0x1800 "
        "(0x1801 = CIO 0 low byte, 0x18C9 = CIO 100 low byte) with bit index bits [26:24]; "
        "raw 32-bit instruction words are included for verification."
    ]
    return UmProgramInfo(
        program_name=program_name,
        total_bytes=len(raw),
        total_words=len(words),
        header_word_count=header_word_count,
        magic_hex=f"0x{magic:08X}",
        checksum_a_hex=f"0x{words[0]:08X}",
        checksum_b_hex=f"0x{words[1]:08X}",
        instructions=instructions,
        mnemonics=mnemonics,
        ladder_diagram=ladder,
        notes=notes,
    )
