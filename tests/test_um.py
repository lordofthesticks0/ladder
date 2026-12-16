"""Unit tests for FINS 03 06 Program Area Read and CP1E User Memory (UM) ladder decoding."""

from __future__ import annotations

import pytest

from openplc.core.driver import PlcProtocolError
from openplc.drivers.omron.fins import (
    FinsHeader,
    build_program_area_read,
    parse_program_area_read,
)
from openplc.drivers.omron.um import decode_cp1e_um, render_ladder_text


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
    """Construct a 336-byte (84-word) synthetic UM image matching CP1E structure."""
    words = [0] * 84
    words[0] = 0x0000BBDB
    words[1] = 0x00006674
    words[2] = 0xA5A55A5A
    words[17] = 84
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
