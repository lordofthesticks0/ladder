"""Omron CP1E User Memory (UM) container parser and ladder instruction inspector."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from ladder.core.driver import PlcProtocolError
from ladder.core.ladder_ir import LadderNode, LadderProgram, LadderRung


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


_CIO_BIT_RE = re.compile(r"^\s*(?:CIO\s*)?(\d+)\.(\d{1,2})\s*$", re.IGNORECASE)


def parse_cio_bit_operand(operand: str) -> tuple[int, int]:
    """Parse an Omron CIO bit operand like `'CIO 0.00'` or `'100.07'` -> `(channel, bit)`."""
    match = _CIO_BIT_RE.match(operand)
    if match is None:
        raise PlcProtocolError(
            f"Unsupported Omron CP1E operand {operand!r}; expected 'CIO <channel>.<bit>' (e.g. 'CIO 0.00')."
        )
    channel = int(match.group(1), 10)
    bit = int(match.group(2), 10)
    if not (0 <= channel <= 6143):
        raise PlcProtocolError(f"CIO channel out of range [0..6143]: {channel}.")
    if not (0 <= bit <= 15):
        raise PlcProtocolError(f"CIO bit out of range [0..15]: {bit}.")
    return channel, bit


def encode_cp1e_cio_instruction(mnemonic: str, operand: str | None = None) -> int:
    """Encode a verified CP1E UM instruction (`LD`, `LD NOT`, `OUT`, `END(001)`) into a 32-bit word."""
    mnem = " ".join(mnemonic.strip().upper().split())
    if mnem in ("END", "END(001)"):
        return 0xC09220E0

    op_bases = {
        "LD": 0x8081,
        "LD NOT": 0x8085,
        "OUT": 0xC0C1,
    }
    if mnem not in op_bases:
        raise PlcProtocolError(
            f"Unsupported Omron CP1E UM instruction {mnemonic!r}; verified set: LD, LD NOT, OUT, END(001)."
        )
    if not operand:
        raise PlcProtocolError(f"Instruction {mnem} requires a CIO bit operand (e.g. 'CIO 0.00').")

    channel, bit = parse_cio_bit_operand(operand)
    is_low_byte = bit < 8
    byte_offset = channel * 2 + (1 if is_low_byte else 0)
    addr = 0x1800 + byte_offset
    if not (0x1800 <= addr < 0x4800):
        raise PlcProtocolError(f"CIO byte address 0x{addr:04X} outside verified CP1E UM CIO window.")
    bit_in_byte = bit if is_low_byte else (bit - 8)
    op_hi = op_bases[mnem] | (bit_in_byte << 8)
    return (op_hi << 16) | addr


def um_to_ladder_program(info: UmProgramInfo) -> LadderProgram:
    """Convert decoded CP1E UmProgramInfo into driver-agnostic LadderProgram IR."""
    rungs: list[LadderRung] = []
    cur_nodes: list[LadderNode] = []
    cur_mnems: list[str] = []
    has_coil = False

    def flush_rung() -> None:
        nonlocal cur_nodes, cur_mnems, has_coil
        if not cur_nodes:
            return
        idx = len(rungs)
        rungs.append(
            LadderRung(
                id=f"rung-{idx}",
                index=idx,
                nodes=cur_nodes,
                raw_mnemonics=cur_mnems,
            )
        )
        cur_nodes = []
        cur_mnems = []
        has_coil = False

    for insn in info.instructions:
        if insn.kind not in ("INSTRUCTION", "UNKNOWN"):
            continue
        if insn.mnemonic.startswith("END"):
            flush_rung()
            break

        node_id = f"cp1e-{insn.word_index}"
        if insn.mnemonic == "LD":
            if has_coil or cur_nodes:
                flush_rung()
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="contact",
                    variant="default",
                    mnemonic="LD",
                    operand=insn.operand or "",
                )
            )
            cur_mnems.append(f"LD {insn.operand or ''}".strip())
        elif insn.mnemonic == "LD NOT":
            if has_coil or cur_nodes:
                flush_rung()
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="contact",
                    variant="negated",
                    mnemonic="LD NOT",
                    operand=insn.operand or "",
                )
            )
            cur_mnems.append(f"LD NOT {insn.operand or ''}".strip())
        elif insn.mnemonic == "OUT":
            has_coil = True
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="coil",
                    variant="default",
                    mnemonic="OUT",
                    operand=insn.operand or "",
                )
            )
            cur_mnems.append(f"OUT {insn.operand or ''}".strip())
        else:
            has_coil = True
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="block",
                    variant="default",
                    mnemonic=insn.mnemonic,
                    operand=insn.operand or insn.raw_hex,
                    operands=[insn.operand] if insn.operand else [insn.raw_hex],
                )
            )
            cur_mnems.append(f"{insn.mnemonic} {insn.operand or insn.raw_hex}".strip())

    flush_rung()
    return LadderProgram(
        driver="omron_cp1e",
        program_name=info.program_name,
        rungs=rungs,
        mnemonics=list(info.mnemonics),
        editable=True,
        notes=list(info.notes),
    )


def ladder_program_to_cp1e_words(program: LadderProgram) -> tuple[list[str], list[int]]:
    """Compile a LadderProgram IR into CP1E mnemonic strings and 32-bit UM instruction words."""
    mnemonics: list[str] = []
    words: list[int] = []

    for rung in program.rungs:
        contacts = [n for n in rung.nodes if n.kind == "contact"]
        coils = [n for n in rung.nodes if n.kind == "coil"]
        blocks = [n for n in rung.nodes if n.kind == "block"]

        if blocks:
            raise PlcProtocolError(
                f"Rung {rung.index + 1}: block '{blocks[0].mnemonic}' is not yet supported in CP1E UM compiler."
            )
        if len(contacts) > 1:
            raise PlcProtocolError(
                f"Rung {rung.index + 1}: only 1 contact per rung is currently verified for CP1E UM encoding "
                "(AND/OR opcodes not yet captured)."
            )
        if not contacts and not coils:
            continue

        for contact in contacts:
            mnem = "LD NOT" if contact.variant == "negated" or contact.mnemonic.upper() == "LD NOT" else "LD"
            words.append(encode_cp1e_cio_instruction(mnem, contact.operand))
            chan, bit = parse_cio_bit_operand(contact.operand)
            mnemonics.append(f"{mnem} CIO {chan}.{bit:02d}")

        for coil in coils:
            if coil.variant not in ("default", None):
                raise PlcProtocolError(
                    f"Rung {rung.index + 1}: coil variant '{coil.variant}' is not verified for CP1E UM encoding."
                )
            words.append(encode_cp1e_cio_instruction("OUT", coil.operand))
            chan, bit = parse_cio_bit_operand(coil.operand)
            mnemonics.append(f"OUT CIO {chan}.{bit:02d}")

    words.append(encode_cp1e_cio_instruction("END(001)"))
    mnemonics.append("END(001)")
    return mnemonics, words


def patch_cp1e_um_program(base_um: bytes, instruction_words: list[int]) -> bytes:
    """Safely patch instruction words into an existing CP1E UM container and update checksums.

    Requires an existing UM image so header/task metadata remain intact; refuses to fabricate
    synthetic UM headers or shift section boundaries if the slot word count does not match.
    """
    decoded = decode_cp1e_um(base_um)
    words = [int.from_bytes(base_um[i : i + 4], "big") for i in range(0, len(base_um), 4)]

    section_inits = [i for i, insn in enumerate(decoded.instructions) if insn.kind == "SECTION_INIT"]
    sentinels = [i for i, insn in enumerate(decoded.instructions) if insn.kind == "SENTINEL"]
    if not section_inits or not sentinels:
        raise PlcProtocolError("Cannot locate SECTION_INIT/CODE_SENTINEL bounds inside CP1E UM image.")

    first_insn_word_idx = decoded.instructions[section_inits[-1]].word_index + 1
    sentinel_word_idx = decoded.instructions[sentinels[0]].word_index
    slot_len = sentinel_word_idx - first_insn_word_idx

    if len(instruction_words) != slot_len:
        raise PlcProtocolError(
            f"CP1E UM fixed-slot safety guard: compiled program has {len(instruction_words)} words, "
            f"but the existing UM instruction slot holds {slot_len} words. "
            "Edit rungs in-place to match the slot length or supply a matching UM template."
        )

    for offset, word in enumerate(instruction_words):
        words[first_insn_word_idx + offset] = word & 0xFFFFFFFF

    patched = update_cp1e_um_checksums(b"".join(w.to_bytes(4, "big") for w in words))
    if not verify_cp1e_um_checksums(patched):
        raise PlcProtocolError("Patched CP1E UM failed checksum verification.")
    decode_cp1e_um(patched)
    return patched
