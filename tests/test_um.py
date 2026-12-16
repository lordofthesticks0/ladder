"""Unit tests for FINS 03 06 Program Area Read and CP1E User Memory (UM) ladder decoding."""

from __future__ import annotations

import pytest

from openplc.core.driver import PlcProtocolError
from openplc.drivers.omron.fins import (
    FinsHeader,
    build_program_area_read,
    parse_program_area_read,
)
from openplc.drivers.omron.um import (
    compute_cp1e_um_checksums,
    decode_cp1e_um,
    render_ladder_text,
    update_cp1e_um_checksums,
    verify_cp1e_um_checksums,
)


def test_build_and_parse_program_area_read() -> None:
    hdr = FinsHeader(sid=0x03)
    cmd = build_program_area_read(offset=256, num_bytes=256, header=hdr)
    assert cmd == hdr.to_bytes() + bytes.fromhex("03 06 ff ff 00 00 01 00 01 00")

    # Normal intermediate chunk (end_code=0x0000, size=4 bytes, is_last=False)
    resp_hdr = FinsHeader(icf=0xC0, sid=0x03).to_bytes()
    raw_ok = resp_hdr + bytes.fromhex("03 06 00 00 ff ff 00 00 00 00 00 04 de ad be ef")
    chunk_ok = parse_program_area_read(raw_ok, expected_sid=0x03)
    assert chunk_ok.offset == 0
    assert chunk_ok.data == b"\xDE\xAD\xBE\xEF"
    assert chunk_ok.is_last is False

    # Final chunk returned by CP1E with end_code=0x1104 and bit 15 (0x8000) set in size_word
    raw_last = resp_hdr + bytes.fromhex("03 06 11 04 ff ff 00 00 01 00 80 04 11 22 33 44")
    chunk_last = parse_program_area_read(raw_last, expected_sid=0x03)
    assert chunk_last.offset == 256
    assert chunk_last.end_code == 0x1104
    assert chunk_last.is_last is True
    assert chunk_last.data == b"\x11\x22\x33\x44"

    # Genuine error without is_last must raise
    raw_err = resp_hdr + bytes.fromhex("03 06 11 01 ff ff 00 00 00 00 00 00")
    with pytest.raises(PlcProtocolError, match="Area classification missing"):
        parse_program_area_read(raw_err, expected_sid=0x03)


def _build_cp1e_um_fixture() -> bytes:
    """Construct a 336-byte (84-word) UM image matching the live CP1E dump."""
    words = [0] * 84
    words[0] = 0x0000BBDB
    words[1] = 0x00006674
    words[2] = 0xA5A55A5A
    words[6] = 0x10000000
    for idx in range(9, 17):
        words[idx] = 0x00202020
    words[17] = 84
    words[18] = 0x0000001A
    for idx in range(26, 42):
        words[idx] = 0x00800000
    words[42] = 0x03400021
    words[59] = 0x00000100
    words[60] = 0x00000019
    words[61] = 0x004E6577  # "New"
    words[62] = 0x0050726F  # "Pro"
    words[63] = 0x00677261  # "gra"
    words[64] = 0x006D3100  # "m1\0"
    words[74] = 0xC0DE26F0  # TASK_PROLOGUE
    words[75] = 0x82140100  # SECTION_INIT
    words[76] = 0x82940000  # SECTION_INIT
    words[77] = 0x80811801  # LD CIO 0.00
    words[78] = 0xC0C118C9  # OUT CIO 100.00
    words[79] = 0xC09220E0  # END(001)
    words[80] = 0x8014DEAD  # CODE_SENTINEL
    words[81] = 0x8094DEAD  # CODE_SENTINEL
    words[82] = 0xC05E0004  # EPILOGUE
    words[83] = 0xC05E06F4  # EPILOGUE
    return b"".join(w.to_bytes(4, "big") for w in words)


def test_decode_cp1e_um_ladder() -> None:
    um_bytes = _build_cp1e_um_fixture()
    prog = decode_cp1e_um(um_bytes)
    assert prog.program_name == "NewProgram1"
    assert prog.total_bytes == 336
    assert prog.total_words == 84
    assert prog.magic_hex == "0xA5A55A5A"
    assert prog.mnemonics == ["LD CIO 0.00", "OUT CIO 100.00", "END(001)"]
    assert prog.ladder_diagram == "\n".join(
        [
            "|--[ CIO 0.00 ]--( CIO 100.00 )--|",
            "|--[ END(001) ]--|",
        ]
    )
    assert render_ladder_text(prog.instructions) == prog.ladder_diagram


def test_um_checksums_and_ld_not_decoding() -> None:
    orig = _build_cp1e_um_fixture()
    assert verify_cp1e_um_checksums(orig) is True

    words = [int.from_bytes(orig[i : i + 4], "big") for i in range(0, len(orig), 4)]
    assert compute_cp1e_um_checksums(words) == (0xBBDB, 0x6674)

    # Patch w77 from LD (0x80811801) to LD NOT (0x80851801) and update checksums
    patched = bytearray(orig)
    patched[77 * 4 : 78 * 4] = (0x80851801).to_bytes(4, "big")
    assert verify_cp1e_um_checksums(bytes(patched)) is False

    updated = update_cp1e_um_checksums(bytes(patched))
    assert verify_cp1e_um_checksums(updated) is True

    prog = decode_cp1e_um(updated)
    assert prog.mnemonics == ["LD NOT CIO 0.00", "OUT CIO 100.00", "END(001)"]
    assert prog.ladder_diagram == "\n".join(
        [
            "|--[/ CIO 0.00 ]--( CIO 100.00 )--|",
            "|--[ END(001) ]--|",
        ]
    )
