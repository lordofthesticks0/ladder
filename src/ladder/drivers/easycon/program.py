"""Easycon FX3UE ladder program & parameter block decoder (`E01` 0x8000 / 0x805C)."""

from __future__ import annotations

import struct
from typing import Any

from pydantic import BaseModel, Field

from ladder.core.driver import PlcProtocolError
from ladder.core.ladder_ir import LadderNode, LadderProgram, LadderRung

PARAM_BASE_ADDR = 0x8000
PARAM_SIZE_BYTES = 0x5C
LADDER_BASE_ADDR = 0x805C

# Standard FX3U Applied Instructions (FNC number -> (mnemonic, operand_count))
FX3U_FNC_SPECS: dict[int, tuple[str, int]] = {
    0: ("CJ", 1),
    1: ("CALL", 1),
    2: ("SRET", 0),
    3: ("IRET", 0),
    4: ("EI", 0),
    5: ("DI", 0),
    6: ("FEND", 0),
    7: ("WDT", 0),
    8: ("FOR", 1),
    9: ("NEXT", 0),
    10: ("CMP", 3),
    11: ("ZCP", 4),
    12: ("MOV", 2),
    13: ("SMOV", 5),
    14: ("CML", 2),
    15: ("BMOV", 3),
    16: ("FMOV", 3),
    17: ("XCH", 2),
    18: ("BCD", 2),
    19: ("BIN", 2),
    20: ("ADD", 3),
    21: ("SUB", 3),
    22: ("MUL", 3),
    23: ("DIV", 3),
    24: ("INC", 1),
    25: ("DEC", 1),
    26: ("WAND", 3),
    27: ("WOR", 3),
    28: ("WXOR", 3),
    29: ("NEG", 1),
    30: ("ROR", 2),
    31: ("ROL", 2),
    32: ("RCR", 2),
    33: ("RCL", 2),
    34: ("SFTR", 4),
    35: ("SFTL", 4),
    36: ("WSFR", 4),
    37: ("WSFL", 4),
    38: ("SFWR", 3),
    39: ("SFRD", 3),
    40: ("ZRST", 2),
    41: ("DECO", 3),
    42: ("ENCO", 3),
    43: ("SUM", 2),
    44: ("BON", 3),
    45: ("MEAN", 3),
    46: ("ANS", 3),
    47: ("ANR", 0),
    48: ("SQR", 2),
    49: ("FLT", 2),
    50: ("REF", 2),
    53: ("HSCS", 3),
    54: ("HSCR", 3),
    55: ("HSZ", 4),
    56: ("SPD", 3),
    57: ("PLSY", 3),
    58: ("PWM", 3),
    59: ("PLSR", 4),
    61: ("SER", 4),
    62: ("ABSD", 4),
    63: ("INCD", 4),
    64: ("TIMR", 3),
    65: ("STMR", 3),
    66: ("ALT", 1),
    67: ("RAMP", 4),
    69: ("SORT", 5),
    73: ("SEGD", 2),
    78: ("FROM", 4),
    79: ("TO", 4),
    80: ("RS", 4),
    81: ("PRUN", 2),
    82: ("ASCI", 3),
    83: ("HEX", 3),
    87: ("RS2", 5),
    102: ("ZPUSH", 1),
    103: ("ZPOP", 1),
    110: ("ECMP", 3),
    111: ("EZCP", 4),
    112: ("EMOV", 2),
    118: ("EBCD", 2),
    119: ("EBIN", 2),
    120: ("EADD", 3),
    121: ("ESUB", 3),
    122: ("EMUL", 3),
    123: ("EDIV", 3),
    124: ("EXP", 2),
    125: ("LOGE", 2),
    126: ("LOG10", 2),
    127: ("ESQR", 2),
    128: ("ENEG", 2),
    129: ("INT", 2),
    130: ("SIN", 2),
    131: ("COS", 2),
    132: ("TAN", 2),
    133: ("ASIN", 2),
    134: ("ACOS", 2),
    135: ("ATAN", 2),
    136: ("RAD", 2),
    137: ("DEG", 2),
    140: ("WSUM", 3),
    141: ("WTOB", 3),
    142: ("BTOW", 3),
    143: ("UNI", 3),
    144: ("DIS", 3),
    147: ("SWAP", 1),
    149: ("SORT2", 5),
    150: ("DSZR", 4),
    156: ("ZRN", 4),
    157: ("PLSV", 3),
    158: ("DRVI", 4),
    159: ("DRVA", 4),
    160: ("TCMP", 5),
    161: ("TZCP", 4),
    162: ("TADD", 3),
    163: ("TSUB", 3),
    164: ("HTOS", 2),
    165: ("STOH", 2),
    166: ("TRD", 1),
    167: ("TWR", 1),
    169: ("HOUR", 3),
    170: ("GRY", 2),
    171: ("GBIN", 2),
    176: ("RD3A", 3),
    177: ("WR3A", 3),
    184: ("RND", 1),
    186: ("DUTY", 3),
    188: ("CRC", 3),
    189: ("HCMOV", 3),
    192: ("BK+", 4),
    193: ("BK-", 4),
    194: ("BKCMP=", 4),
    195: ("BKCMP>", 4),
    196: ("BKCMP<", 4),
    197: ("BKCMP<>", 4),
    198: ("BKCMP<=", 4),
    199: ("BKCMP>=", 4),
    210: ("FDEL", 3),
    211: ("FINS", 3),
    212: ("POP", 3),
    213: ("SFR", 2),
    214: ("SFL", 2),
    224: ("LD=", 2),
    225: ("LD>", 2),
    226: ("LD<", 2),
    228: ("LD<>", 2),
    229: ("LD<=", 2),
    230: ("LD>=", 2),
    232: ("AND=", 2),
    233: ("AND>", 2),
    234: ("AND<", 2),
    236: ("AND<>", 2),
    237: ("AND<=", 2),
    238: ("AND>=", 2),
    240: ("OR=", 2),
    241: ("OR>", 2),
    242: ("OR<", 2),
    244: ("OR<>", 2),
    245: ("OR<=", 2),
    246: ("OR>=", 2),
    256: ("LIMIT", 4),
    257: ("BAND", 4),
    258: ("ZONE", 4),
    259: ("SCL", 3),
    260: ("DABIN", 2),
    261: ("BINDA", 2),
    269: ("SCL2", 3),
    270: ("IVCK", 3),
    276: ("ADPRW", 5),
    280: ("HSCT", 4),
}

_STACK_OPS: dict[int, str] = {
    0xFFF8: "ANB",
    0xFFF9: "ORB",
    0xFFFA: "MPS",
    0xFFFB: "MRD",
    0xFFFC: "MPP",
    0xFFFD: "INV",
}

_BASIC_BIT_PREFIXES: dict[int, str] = {
    0x2: "LD",
    0x3: "LDI",
    0x4: "AND",
    0x5: "ANI",
    0x6: "OR",
    0x7: "ORI",
    0xC: "OUT",
    0xD: "SET",
    0xE: "RST",
}

_EXT_BIT_OPS: dict[int, str] = {
    0x0002: "OUT",
    0x0003: "SET",
    0x0004: "RST",
    0x000C: "RST",
    0x01C2: "LD",
    0x01C3: "LDI",
    0x01C4: "AND",
    0x01C5: "ANI",
    0x01C6: "OR",
    0x01C7: "ORI",
    0x01CA: "LDP",
    0x01CB: "LDF",
    0x01CC: "ANDP",
    0x01CD: "ANDF",
    0x01CE: "ORP",
    0x01CF: "ORF",
}


class Fx3uInstruction(BaseModel):
    """Single decoded instruction from Easycon FX3UE program memory."""

    step: int
    byte_offset: int
    raw_hex: str
    kind: str  # BASIC, EXT_BIT, TIMER, COUNTER, APPLIED, END, NOP, UNKNOWN
    mnemonic: str
    operands: list[str] = Field(default_factory=list)


class Fx3uParameterBlock(BaseModel):
    """Decoded 92-byte FX3U parameter header at `E01 0x8000..0x805B`."""

    capacity_code: int
    capacity_steps: int | None = None
    title: str = ""
    header_words: list[int] = Field(default_factory=list)
    raw_hex: str


class Fx3uProgramInfo(BaseModel):
    """Decoded Easycon FX3UE compiled ladder program."""

    total_bytes: int
    total_steps: int
    instruction_count: int
    unknown_count: int
    parameters: Fx3uParameterBlock | None = None
    instructions: list[Fx3uInstruction] = Field(default_factory=list)
    mnemonics: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _decode_bit12(val12: int) -> str:
    if 0x000 <= val12 <= 0x3FF:
        return f"S{val12}"
    if 0x400 <= val12 <= 0x4FF:
        return f"X{val12 - 0x400:03o}"
    if 0x500 <= val12 <= 0x5FF:
        return f"Y{val12 - 0x500:03o}"
    if 0x600 <= val12 <= 0x6FF:
        return f"T{val12 - 0x600}"
    if 0x800 <= val12 <= 0xDFF:
        return f"M{val12 - 0x800}"
    if 0xE00 <= val12 <= 0xEFF:
        return f"C{val12 - 0xE00}"
    if 0xF00 <= val12 <= 0xFFF:
        return f"M{8000 + (val12 - 0xF00)}"
    return f"BIT_0x{val12:03X}"


def _decode_ext_bit_word(word: int) -> str | None:
    if 0x8000 <= word <= 0x8FFF:
        return _decode_bit12(word - 0x8000)
    if 0x9000 <= word <= 0x90FF:
        return f"M{8256 + (word - 0x9000)}"
    if 0x9C00 <= word <= 0xA7FF:
        return f"S{1000 + (word - 0x9C00)}"
    if 0xA800 <= word <= 0xBFFF:
        return f"M{1536 + (word - 0xA800)}"
    return None


def _decode_op16(w0: int, w1: int) -> tuple[str, bool]:
    h0, l0 = (w0 >> 8) & 0xFF, w0 & 0xFF
    h1, l1 = (w1 >> 8) & 0xFF, w1 & 0xFF
    val16 = (l1 << 8) | l0

    if h0 == 0x80 and h1 == 0x80:
        signed = val16 - 65536 if val16 >= 32768 else val16
        return f"K{signed}", True
    if h0 == 0x82 and h1 in (0x80, 0x82):
        return f"H{val16:04X}", True
    if h0 == 0x84 and h1 == 0x80:
        return _decode_bit12(val16), True
    if h0 == 0x86 and h1 == 0x86:
        return f"D{val16 // 2}", True
    if h0 == 0x86 and h1 == 0x88:
        return f"D{1000 + (val16 // 2)}", True
    if h0 == 0x86 and h1 == 0x80:
        return f"D{8000 + (val16 // 2)}", True
    if h0 == 0x86 and h1 == 0x84:
        if val16 >= 0x0200:
            return f"C{200 + ((val16 - 0x0200) // 4)}", True
        return f"C{val16 // 2}", True
    return f"RAW16(0x{w0:04X},0x{w1:04X})", False


def _decode_op32(w0: int, w1: int, w2: int, w3: int) -> tuple[str, bool]:
    h0, l0 = (w0 >> 8) & 0xFF, w0 & 0xFF
    h1, l1 = (w1 >> 8) & 0xFF, w1 & 0xFF
    h2, l2 = (w2 >> 8) & 0xFF, w2 & 0xFF
    h3, l3 = (w3 >> 8) & 0xFF, w3 & 0xFF

    if (h0, h1, h2, h3) == (0x80, 0x90, 0x80, 0x80):
        fval = struct.unpack("<f", bytes((l0, l1, l2, l3)))[0]
        return f"E{fval:.6g}", True
    if (h0, h1, h2, h3) == (0x80, 0x80, 0x80, 0x80):
        ival = struct.unpack("<i", bytes((l0, l1, l2, l3)))[0]
        return f"K{ival}", True
    if h2 == 0x80 and h3 == 0x80:
        return _decode_op16(w0, w1)
    return f"RAW32(0x{w0:04X},0x{w1:04X},0x{w2:04X},0x{w3:04X})", False


def decode_fx3u_parameters(param_bytes: bytes) -> Fx3uParameterBlock:
    """Decode the 92-byte FX3U parameter header read via `E01 0x8000` (len 0x5C)."""
    if len(param_bytes) < 0x5C:
        raise PlcProtocolError(
            f"Expected at least 92 bytes (0x5C) for FX3U parameter block, got {len(param_bytes)}."
        )
    header_words = list(struct.unpack_from("<46H", param_bytes, 0))
    capacity_code = header_words[0]
    capacity_steps = capacity_code * 1000 if capacity_code in (2, 4, 8, 16, 32, 64) else None
    title_raw = param_bytes[8:48].decode("ascii", errors="replace").rstrip(" \x00")
    return Fx3uParameterBlock(
        capacity_code=capacity_code,
        capacity_steps=capacity_steps,
        title=title_raw,
        header_words=header_words,
        raw_hex=param_bytes[:0x5C].hex(" "),
    )


def trim_fx3u_ladder_bytes(raw: bytes) -> bytes:
    """Trim trailing 0xFF flash padding after the `0x000F` (END) instruction if present."""
    for idx in range(0, len(raw) - 3, 2):
        if raw[idx : idx + 4] == b"\x0f\x00\xff\xff":
            return raw[: idx + 2]
    if len(raw) % 2 == 1:
        return raw[:-1]
    return raw


def decode_fx3u_program(
    ladder_bytes: bytes,
    param_bytes: bytes | None = None,
) -> Fx3uProgramInfo:
    """Decode Easycon FX3UE compiled ladder bytecode starting at `0x805C`."""
    trimmed = trim_fx3u_ladder_bytes(ladder_bytes)
    if len(trimmed) < 2 or len(trimmed) % 2 != 0:
        raise PlcProtocolError(
            f"Unexpected FX3U ladder program size ({len(trimmed)} bytes; expected non-empty even length)."
        )

    words = list(struct.unpack(f"<{len(trimmed) // 2}H", trimmed))
    params = decode_fx3u_parameters(param_bytes) if param_bytes is not None else None

    instructions: list[Fx3uInstruction] = []
    mnemonics: list[str] = []
    unknown_count = 0

    def add_insn(
        step: int,
        consumed_words: list[int],
        kind: str,
        mnemonic: str,
        operands: list[str] | None = None,
    ) -> None:
        ops = operands or []
        instructions.append(
            Fx3uInstruction(
                step=step,
                byte_offset=step * 2,
                raw_hex=" ".join(f"{w:04X}" for w in consumed_words),
                kind=kind,
                mnemonic=mnemonic,
                operands=ops,
            )
        )
        mnemonics.append(f"{mnemonic} {' '.join(ops)}".strip())

    idx = 0
    total_steps = len(words)
    while idx < total_steps:
        step = idx
        w = words[idx]

        if w == 0x000F:
            add_insn(step, [w], "END", "END")
            idx += 1
            continue

        if w == 0x0000:
            add_insn(step, [w], "NOP", "NOP")
            idx += 1
            continue

        if w in _STACK_OPS:
            add_insn(step, [w], "BASIC", _STACK_OPS[w])
            idx += 1
            continue

        if w in _EXT_BIT_OPS and idx + 1 < total_steps:
            op_word = words[idx + 1]
            decoded = _decode_ext_bit_word(op_word)
            mnem = _EXT_BIT_OPS[w]
            if decoded is None:
                unknown_count += 1
                add_insn(step, [w, op_word], "UNKNOWN", mnem, [f"EXTBIT_0x{op_word:04X}"])
            else:
                add_insn(step, [w, op_word], "EXT_BIT", mnem, [decoded])
            idx += 2
            continue

        top_nibble = (w >> 12) & 0xF
        if top_nibble in _BASIC_BIT_PREFIXES:
            pref = _BASIC_BIT_PREFIXES[top_nibble]
            add_insn(step, [w], "BASIC", pref, [_decode_bit12(w & 0x0FFF)])
            idx += 1
            continue

        if 0x0600 <= w <= 0x06FF and idx + 2 < total_steps:
            op_str, ok = _decode_op16(words[idx + 1], words[idx + 2])
            if not ok:
                unknown_count += 1
            add_insn(
                step,
                words[idx : idx + 3],
                "TIMER",
                "OUT",
                [f"T{w - 0x0600}", op_str],
            )
            idx += 3
            continue

        if 0x0E00 <= w <= 0x0EFF:
            cnum = w - 0x0E00
            if cnum >= 200 and idx + 4 < total_steps:
                op_str, ok = _decode_op32(
                    words[idx + 1], words[idx + 2], words[idx + 3], words[idx + 4]
                )
                if not ok:
                    unknown_count += 1
                add_insn(step, words[idx : idx + 5], "COUNTER", "OUT", [f"C{cnum}", op_str])
                idx += 5
                continue
            if cnum < 200 and idx + 2 < total_steps:
                op_str, ok = _decode_op16(words[idx + 1], words[idx + 2])
                if not ok:
                    unknown_count += 1
                add_insn(step, words[idx : idx + 3], "COUNTER", "OUT", [f"C{cnum}", op_str])
                idx += 3
                continue

        base_op = w & 0xEFFF
        is_pulse = bool(w & 0x1000)
        if 0x0010 <= base_op <= 0x03FF:
            is32 = bool(base_op & 1)
            fnc = (base_op - 0x0010) // 2
            spec = FX3U_FNC_SPECS.get(fnc)
            if spec is not None:
                fname, nargs = spec
                words_per_op = 4 if is32 else 2
                needed = 1 + nargs * words_per_op
                if idx + needed <= total_steps:
                    ops: list[str] = []
                    cur = idx + 1
                    for _ in range(nargs):
                        if is32:
                            op_str, ok = _decode_op32(
                                words[cur], words[cur + 1], words[cur + 2], words[cur + 3]
                            )
                            cur += 4
                        else:
                            op_str, ok = _decode_op16(words[cur], words[cur + 1])
                            cur += 2
                        if not ok:
                            unknown_count += 1
                        ops.append(op_str)

                    mnem = fname
                    if is32 and not mnem.startswith("E"):
                        mnem = "D" + mnem
                    if is_pulse and not mnem.endswith("P"):
                        mnem = mnem + "P"
                    add_insn(step, words[idx : idx + needed], "APPLIED", mnem, ops)
                    idx = cur
                    continue

        unknown_count += 1
        add_insn(step, [w], "UNKNOWN", f"UNK_0x{w:04X}")
        idx += 1

    notes: list[str] = [
        f"Decoded {len(instructions)} instructions across {total_steps} steps ({len(trimmed)} bytes) "
        f"starting at E01 0x{LADDER_BASE_ADDR:04X}."
    ]
    return Fx3uProgramInfo(
        total_bytes=len(trimmed),
        total_steps=total_steps,
        instruction_count=len(instructions),
        unknown_count=unknown_count,
        parameters=params,
        instructions=instructions,
        mnemonics=mnemonics,
        notes=notes,
    )


def summarize_program_for_backup(program: Fx3uProgramInfo) -> dict[str, Any]:
    """Return a compact JSON-serializable summary of a decoded Fx3uProgramInfo."""
    return program.model_dump(mode="json")


_STACK_BY_MNEM: dict[str, int] = {v: k for k, v in _STACK_OPS.items()}
_BASIC_BIT_BY_MNEM: dict[str, int] = {v: k for k, v in _BASIC_BIT_PREFIXES.items()}
_EXT_BIT_BY_MNEM: dict[str, int] = {
    "OUT": 0x0002,
    "SET": 0x0003,
    "RST": 0x0004,
    "LD": 0x01C2,
    "LDI": 0x01C3,
    "AND": 0x01C4,
    "ANI": 0x01C5,
    "OR": 0x01C6,
    "ORI": 0x01C7,
    "LDP": 0x01CA,
    "LDF": 0x01CB,
    "ANDP": 0x01CC,
    "ANDF": 0x01CD,
    "ORP": 0x01CE,
    "ORF": 0x01CF,
}
_FNC_BY_NAME: dict[str, tuple[int, int]] = {
    name: (fnc, nargs) for fnc, (name, nargs) in FX3U_FNC_SPECS.items()
}


def _encode_bit12(token: str) -> int | None:
    tok = token.strip().upper()
    if len(tok) < 2:
        return None
    prefix, rest = tok[0], tok[1:]
    try:
        if prefix == "S":
            n = int(rest, 10)
            return n if 0 <= n <= 999 else None
        if prefix == "X":
            n = int(rest, 8)
            return (0x400 + n) if 0 <= n <= 0xFF else None
        if prefix == "Y":
            n = int(rest, 8)
            return (0x500 + n) if 0 <= n <= 0xFF else None
        if prefix == "T":
            n = int(rest, 10)
            return (0x600 + n) if 0 <= n <= 255 else None
        if prefix == "M":
            n = int(rest, 10)
            if 0 <= n <= 1535:
                return 0x800 + n
            if 8000 <= n <= 8255:
                return 0xF00 + (n - 8000)
            return None
        if prefix == "C":
            n = int(rest, 10)
            return (0xE00 + n) if 0 <= n <= 255 else None
    except ValueError:
        return None
    return None


def _encode_ext_bit_word(token: str) -> int | None:
    b12 = _encode_bit12(token)
    if b12 is not None:
        return 0x8000 + b12
    tok = token.strip().upper()
    if len(tok) < 2:
        return None
    prefix, rest = tok[0], tok[1:]
    try:
        n = int(rest, 10)
    except ValueError:
        return None
    if prefix == "M":
        if 1536 <= n <= 7679:
            return 0xA800 + (n - 1536)
        if 8256 <= n <= 8511:
            return 0x9000 + (n - 8256)
    if prefix == "S" and 1000 <= n <= 4095:
        return 0x9C00 + (n - 1000)
    return None


def _encode_op16(token: str) -> tuple[int, int]:
    tok = token.strip().upper()
    if tok.startswith("K"):
        val = int(tok[1:], 10)
        u16 = val & 0xFFFF
        return (0x8000 | (u16 & 0xFF), 0x8000 | ((u16 >> 8) & 0xFF))
    if tok.startswith("H"):
        u16 = int(tok[1:], 16) & 0xFFFF
        return (0x8200 | (u16 & 0xFF), 0x8000 | ((u16 >> 8) & 0xFF))
    if tok.startswith("D"):
        n = int(tok[1:], 10)
        if 0 <= n <= 999:
            v = n * 2
            return (0x8600 | (v & 0xFF), 0x8600 | ((v >> 8) & 0xFF))
        if 1000 <= n <= 7999:
            v = (n - 1000) * 2
            return (0x8600 | (v & 0xFF), 0x8800 | ((v >> 8) & 0xFF))
        if 8000 <= n <= 8511:
            v = (n - 8000) * 2
            return (0x8600 | (v & 0xFF), 0x8000 | ((v >> 8) & 0xFF))
    if tok.startswith("C"):
        n = int(tok[1:], 10)
        if 0 <= n <= 199:
            v = n * 2
            return (0x8600 | (v & 0xFF), 0x8400 | ((v >> 8) & 0xFF))
        if 200 <= n <= 255:
            v = 0x0200 + (n - 200) * 4
            return (0x8600 | (v & 0xFF), 0x8400 | ((v >> 8) & 0xFF))
    b12 = _encode_bit12(tok)
    if b12 is not None:
        return (0x8400 | (b12 & 0xFF), 0x8000 | ((b12 >> 8) & 0xFF))
    raise PlcProtocolError(f"Unsupported FX3U 16-bit operand: {token!r}")


def _encode_op32(token: str) -> tuple[int, int, int, int]:
    tok = token.strip().upper()
    if tok.startswith("E"):
        raw = struct.pack("<f", float(tok[1:]))
        return (0x8000 | raw[0], 0x9000 | raw[1], 0x8000 | raw[2], 0x8000 | raw[3])
    if tok.startswith("K"):
        raw = struct.pack("<i", int(tok[1:], 10))
        return (0x8000 | raw[0], 0x8000 | raw[1], 0x8000 | raw[2], 0x8000 | raw[3])
    w0, w1 = _encode_op16(tok)
    return (w0, w1, 0x8000, 0x8000)


def encode_fx3u_instruction(text: str) -> bytes:
    """Encode a single FX3U mnemonic line (e.g. `'LD M1534'`, `'OUT Y001'`, `'MOV K10 D100'`, `'END'`) into LE 16-bit words."""
    parts = text.strip().split()
    if not parts:
        raise PlcProtocolError("Empty FX3U instruction line.")
    mnem = parts[0].upper()
    ops = parts[1:]

    if mnem == "END" and not ops:
        return struct.pack("<H", 0x000F)
    if mnem in _STACK_BY_MNEM and not ops:
        return struct.pack("<H", _STACK_BY_MNEM[mnem])

    # Timer / Counter OUT: `OUT T20 K100` or `OUT C235 K999999`
    if mnem == "OUT" and len(ops) == 2:
        target = ops[0].upper()
        if target.startswith("T"):
            tnum = int(target[1:], 10)
            if not (0 <= tnum <= 255):
                raise PlcProtocolError(f"Timer index out of range: {target}")
            w1, w2 = _encode_op16(ops[1])
            return struct.pack("<3H", 0x0600 + tnum, w1, w2)
        if target.startswith("C"):
            cnum = int(target[1:], 10)
            if not (0 <= cnum <= 255):
                raise PlcProtocolError(f"Counter index out of range: {target}")
            if cnum >= 200:
                w1, w2, w3, w4 = _encode_op32(ops[1])
                return struct.pack("<5H", 0x0E00 + cnum, w1, w2, w3, w4)
            w1, w2 = _encode_op16(ops[1])
            return struct.pack("<3H", 0x0E00 + cnum, w1, w2)

    # Single-word basic bit instruction or 2-word extended bit instruction
    if len(ops) == 1 and (mnem in _BASIC_BIT_BY_MNEM or mnem in _EXT_BIT_BY_MNEM):
        b12 = _encode_bit12(ops[0])
        is_coil_op = mnem in ("OUT", "SET", "RST")
        if is_coil_op:
            # Timer/Counter RST uses dedicated 2-word opcode 0x000C (e.g. `RST C235` -> `000C 8EEB`)
            if mnem == "RST" and b12 is not None and (0x600 <= b12 <= 0x6FF or 0xE00 <= b12 <= 0xEFF):
                return struct.pack("<2H", 0x000C, 0x8000 | b12)
            # Single-word coil opcodes (0xC/0xD/0xE) apply only to S0..S999, Y000..Y377, M0..M1535.
            # Special relays M8000..M8255 (0xF00..0xFFF) and extended M/S coils use 2-word 0x0002/0x0003/0x0004.
            if b12 is not None:
                if (0x000 <= b12 <= 0x3E7) or (0x500 <= b12 <= 0x5FF) or (0x800 <= b12 <= 0xDFF):
                    return struct.pack("<H", (_BASIC_BIT_BY_MNEM[mnem] << 12) | b12)
                if 0xF00 <= b12 <= 0xFFF:
                    return struct.pack("<2H", _EXT_BIT_BY_MNEM[mnem], 0x8000 | b12)
                raise PlcProtocolError(f"Unsupported coil operand for {mnem}: {ops[0]!r}")
            ext_w = _encode_ext_bit_word(ops[0])
            if ext_w is not None:
                return struct.pack("<2H", _EXT_BIT_BY_MNEM[mnem], ext_w)
        else:
            if mnem in _BASIC_BIT_BY_MNEM and b12 is not None:
                return struct.pack("<H", (_BASIC_BIT_BY_MNEM[mnem] << 12) | b12)
            ext_op = _EXT_BIT_BY_MNEM.get(mnem)
            ext_w = _encode_ext_bit_word(ops[0])
            if ext_op is not None and ext_w is not None:
                return struct.pack("<2H", ext_op, ext_w)

    # Applied instructions (16-bit, 32-bit D-prefix, pulse P-suffix)
    candidates: list[tuple[str, bool, bool]] = [(mnem, False, False)]
    if mnem.endswith("P") and len(mnem) > 1:
        candidates.append((mnem[:-1], False, True))
    if mnem.startswith("D") and len(mnem) > 1:
        candidates.append((mnem[1:], True, False))
    if mnem.startswith("D") and mnem.endswith("P") and len(mnem) > 2:
        candidates.append((mnem[1:-1], True, True))

    for base_name, is32, is_pulse in candidates:
        spec = _FNC_BY_NAME.get(base_name)
        if spec is None:
            continue
        fnc, nargs = spec
        if len(ops) != nargs:
            continue
        if base_name.startswith("E") and 110 <= fnc <= 137 and not is32:
            # Floating-point instructions (EMOV, EADD, ECMP, etc.) are always 32-bit (odd opcode)
            is32 = True
        opcode = 0x0010 + fnc * 2 + (1 if is32 else 0)
        if is_pulse:
            opcode |= 0x1000
        words = [opcode]
        for op in ops:
            if is32:
                words.extend(_encode_op32(op))
            else:
                words.extend(_encode_op16(op))
        return struct.pack(f"<{len(words)}H", *words)

    raise PlcProtocolError(f"Unsupported FX3U instruction: {text!r}")


def encode_fx3u_program(instructions: list[str], *, append_end: bool = True) -> bytes:
    """Compile a list of FX3U mnemonic strings into raw LE bytecode ending with `END` (`0x000F`)."""
    buf = bytearray()
    for line in instructions:
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#") or cleaned.startswith(";"):
            continue
        buf.extend(encode_fx3u_instruction(cleaned))
    if append_end and not bytes(buf).endswith(b"\x0f\x00"):
        buf.extend(b"\x0f\x00")
    if not buf:
        raise PlcProtocolError("Cannot encode empty FX3U program.")
    return bytes(buf)


_FX3U_CONTACT_VARIANTS: dict[str, str] = {
    "LD": "default",
    "AND": "default",
    "OR": "default",
    "LDI": "negated",
    "ANI": "negated",
    "ORI": "negated",
    "LDP": "risingEdge",
    "ANDP": "risingEdge",
    "ORP": "risingEdge",
    "LDF": "fallingEdge",
    "ANDF": "fallingEdge",
    "ORF": "fallingEdge",
}

_FX3U_COIL_VARIANTS: dict[str, str] = {
    "OUT": "default",
    "SET": "set",
    "RST": "reset",
}

_FX3U_VARIANT_TO_LD = {
    "default": "LD",
    "negated": "LDI",
    "risingEdge": "LDP",
    "fallingEdge": "LDF",
}
_FX3U_VARIANT_TO_AND = {
    "default": "AND",
    "negated": "ANI",
    "risingEdge": "ANDP",
    "fallingEdge": "ANDF",
}
_FX3U_VARIANT_TO_OR = {
    "default": "OR",
    "negated": "ORI",
    "risingEdge": "ORP",
    "fallingEdge": "ORF",
}
_FX3U_VARIANT_TO_COIL = {
    "default": "OUT",
    "set": "SET",
    "reset": "RST",
}


def fx3u_to_ladder_program(info: Fx3uProgramInfo) -> LadderProgram:
    """Convert decoded Fx3uProgramInfo into driver-agnostic LadderProgram IR."""
    rungs: list[LadderRung] = []
    cur_nodes: list[LadderNode] = []
    cur_mnems: list[str] = []
    has_output = False
    or_branch = 0

    def flush_rung() -> None:
        nonlocal cur_nodes, cur_mnems, has_output, or_branch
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
        has_output = False
        or_branch = 0

    for insn in info.instructions:
        mnem = insn.mnemonic.upper()
        if insn.kind == "END":
            flush_rung()
            break
        if insn.kind == "NOP":
            continue

        node_id = f"fx3u-{insn.step}"
        text = f"{insn.mnemonic} {' '.join(insn.operands)}".strip()

        if mnem in ("LD", "LDI", "LDP", "LDF"):
            if has_output or cur_nodes:
                flush_rung()
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="contact",
                    variant=_FX3U_CONTACT_VARIANTS[mnem],  # type: ignore[arg-type]
                    mnemonic=mnem,
                    operand=insn.operands[0] if insn.operands else "",
                    operands=list(insn.operands),
                    branch=0,
                )
            )
            cur_mnems.append(text)
        elif mnem in ("AND", "ANI", "ANDP", "ANDF"):
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="contact",
                    variant=_FX3U_CONTACT_VARIANTS[mnem],  # type: ignore[arg-type]
                    mnemonic=mnem,
                    operand=insn.operands[0] if insn.operands else "",
                    operands=list(insn.operands),
                    branch=0,
                )
            )
            cur_mnems.append(text)
        elif mnem in ("OR", "ORI", "ORP", "ORF"):
            or_branch += 1
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="contact",
                    variant=_FX3U_CONTACT_VARIANTS[mnem],  # type: ignore[arg-type]
                    mnemonic=mnem,
                    operand=insn.operands[0] if insn.operands else "",
                    operands=list(insn.operands),
                    branch=or_branch,
                )
            )
            cur_mnems.append(text)
        elif insn.kind in ("BASIC", "EXT_BIT") and mnem in _FX3U_COIL_VARIANTS and len(insn.operands) == 1:
            has_output = True
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="coil",
                    variant=_FX3U_COIL_VARIANTS[mnem],  # type: ignore[arg-type]
                    mnemonic=mnem,
                    operand=insn.operands[0],
                    operands=list(insn.operands),
                    branch=0,
                )
            )
            cur_mnems.append(text)
        else:
            if mnem.startswith("LD") and (has_output or cur_nodes):
                flush_rung()
            if insn.kind in ("TIMER", "COUNTER") or not mnem.startswith(("LD", "AND", "OR")):
                has_output = True
            cur_nodes.append(
                LadderNode(
                    id=node_id,
                    kind="block",
                    variant="default",
                    mnemonic=insn.mnemonic,
                    operand=" ".join(insn.operands),
                    operands=list(insn.operands),
                    branch=0,
                )
            )
            cur_mnems.append(text)

    flush_rung()
    title = info.parameters.title if info.parameters and info.parameters.title else "main"
    return LadderProgram(
        driver="easycon_fx3ue",
        program_name=title,
        rungs=rungs,
        mnemonics=list(info.mnemonics),
        editable=True,
        notes=list(info.notes),
    )


def ladder_program_to_fx3u_mnemonics(program: LadderProgram) -> list[str]:
    """Compile a LadderProgram IR into FX3U mnemonic lines ending with `END`."""
    lines: list[str] = []
    for rung in program.rungs:
        if not rung.nodes:
            continue
        contacts = [n for n in rung.nodes if n.kind == "contact"]
        blocks = [n for n in rung.nodes if n.kind == "block"]
        coils = [n for n in rung.nodes if n.kind == "coil"]

        series_contacts = [c for c in contacts if c.branch == 0]
        parallel_contacts = [c for c in contacts if c.branch > 0]

        started_with_ld_block = bool(
            not series_contacts and blocks and blocks[0].mnemonic.upper().startswith("LD")
        )

        for idx, contact in enumerate(series_contacts):
            if not contact.operand.strip():
                raise PlcProtocolError(f"Rung {rung.index + 1}: contact is missing an operand.")
            if idx == 0 and not started_with_ld_block:
                op = _FX3U_VARIANT_TO_LD.get(contact.variant, "LD")
            else:
                op = _FX3U_VARIANT_TO_AND.get(contact.variant, "AND")
            lines.append(f"{op} {contact.operand.strip().upper()}")

        for p_contact in parallel_contacts:
            if not p_contact.operand.strip():
                raise PlcProtocolError(f"Rung {rung.index + 1}: parallel contact is missing an operand.")
            op = _FX3U_VARIANT_TO_OR.get(p_contact.variant, "OR")
            lines.append(f"{op} {p_contact.operand.strip().upper()}")

        for block in blocks:
            ops = block.operands if block.operands else ([block.operand] if block.operand else [])
            clean_ops = " ".join(o.strip().upper() for o in ops if o.strip())
            lines.append(f"{block.mnemonic.strip().upper()} {clean_ops}".strip())

        for coil in coils:
            if not coil.operand.strip():
                raise PlcProtocolError(f"Rung {rung.index + 1}: coil is missing an operand.")
            op = _FX3U_VARIANT_TO_COIL.get(coil.variant, "OUT")
            lines.append(f"{op} {coil.operand.strip().upper()}")

    if not lines or lines[-1] != "END":
        lines.append("END")
    return lines
