"""Unit tests for Easycon FX3UE compiled ladder and parameter decoding using live hex vectors."""

from pathlib import Path

import pytest

from ladder.core.driver import PlcProtocolError
from ladder.drivers.easycon.program import (
    decode_fx3u_parameters,
    decode_fx3u_program,
    encode_fx3u_instruction,
    encode_fx3u_program,
    trim_fx3u_ladder_bytes,
)


def test_decode_parameter_block_live_capture() -> None:
    param_bytes = (
        bytes.fromhex("1000000000000000")
        + (b" " * 40)
        + bytes.fromhex("f409ff0bf401e703640ec70edc0eff0e9001fe03")
        + (b"\x00" * 24)
    )
    assert len(param_bytes) == 0x5C
    params = decode_fx3u_parameters(param_bytes)
    assert params.capacity_code == 16
    assert params.capacity_steps == 16000


def test_decode_live_emergency_and_ph_rungs() -> None:
    # Steps 0..115 from 192.168.1.10: Emergency + Sensor pH Hidroponik RD3A/FLT/ESUB/ECMP
    words_hex = (
        "3404 FFFA 5864 C80A FFFC 586F C814 C828 "
        "280A 01CC 8F0B 0170 8000 8000 8600 8600 8640 8606 "
        "280A 0072 8640 8606 8668 8606 "
        "0103 8668 8606 8000 8000 866C 8606 8000 8000 8670 8606 8000 8000 "
        "280A 00ED 8690 8606 8000 8000 8000 9000 80B0 8040 8420 800B 8000 8000"
    )
    bytecode = b"".join(int(w, 16).to_bytes(2, "little") for w in words_hex.split())
    prog = decode_fx3u_program(bytecode)
    assert prog.unknown_count == 0
    assert prog.mnemonics == [
        "LDI X004",
        "MPS",
        "ANI M100",
        "OUT M10",
        "MPP",
        "ANI M111",
        "OUT M20",
        "OUT M40",
        "LD M10",
        "ANDP M8011",
        "RD3A K0 D0 D800",
        "LD M10",
        "FLT D800 D820",
        "ESUB D820 D822 D824",
        "LD M10",
        "ECMP D840 E5.5 M800",
    ]


def test_decode_live_rs485_adprw_flow_and_rtc_rungs() -> None:
    words_hex = (
        # MOV H3081 D8420 / RST M8430 / SET M8410 / ADPRW K1 H0003 H0000 K4 D950
        "0028 8281 8030 8648 8003 "
        "0004 90AE "
        "0003 909A "
        "0238 8001 8000 8203 8000 8200 8000 8004 8000 866C 8607 "
        # OUT C235 K999999 / DMOV C235 D1100 / EDIV D1105 E7.5 D1110 / RST C235
        "0EEB 803F 8042 800F 8000 "
        "0029 868C 8402 8000 8000 86C8 8800 8000 8000 "
        "0107 86D2 8800 8000 8000 8000 9000 80F0 8040 86DC 8800 8000 8000 "
        "000C 8EEB "
        # Grow light RTC rung through END (steps 1207..1237)
        "280A 6828 01C5 A9D0 "
        "0028 861A 8000 86D0 8807 "
        "0028 861C 8000 8698 8808 "
        "0028 861E 8000 8660 8809 "
        "01EC 8660 8809 8006 8000 "
        "01EA 8660 8809 8015 8000 "
        "C501 000F"
    )
    bytecode = b"".join(int(w, 16).to_bytes(2, "little") for w in words_hex.split())
    # Append flash 0xFFFF padding to verify trim_fx3u_ladder_bytes
    padded = bytecode + (b"\xff" * 64)
    prog = decode_fx3u_program(padded)
    assert prog.unknown_count == 0
    assert prog.total_bytes == len(bytecode)
    assert prog.mnemonics == [
        "MOV H3081 D8420",
        "RST M8430",
        "SET M8410",
        "ADPRW K1 H0003 H0000 K4 D950",
        "OUT C235 K999999",
        "DMOV C235 D1100",
        "EDIV D1105 E7.5 D1110",
        "RST C235",
        "LD M10",
        "OR M40",
        "ANI M2000",
        "MOV D8013 D2000",
        "MOV D8014 D2100",
        "MOV D8015 D2200",
        "AND>= D2200 K6",
        "AND<= D2200 K21",
        "OUT Y001",
        "END",
    ]


def test_decode_pulse_applied_instruction() -> None:
    # INCP D10 -> base 0x0010 + 24*2 = 0x0040, + pulse bit 0x1000 = 0x1040, operand D10 (0x8614, 0x8600)
    bytecode = b"".join(int(w, 16).to_bytes(2, "little") for w in ("1040", "8614", "8600", "000F"))
    prog = decode_fx3u_program(bytecode)
    assert prog.unknown_count == 0
    assert prog.mnemonics == ["INCP D10", "END"]
    backup_bin = Path("backups/easycon_fx3ue_original.bin")
    if backup_bin.exists():
        full_prog = decode_fx3u_program(backup_bin.read_bytes())
        assert full_prog.unknown_count == 0


def test_encode_fx3u_program_round_trip() -> None:
    from ladder.drivers.easycon.program import encode_fx3u_program

    lines = [
        "# Live-verified minimal test rung + applied instructions",
        "LD M1534",
        "OUT M1535",
        "LDI X004",
        "MPS",
        "ANI M100",
        "OUT M10",
        "MPP",
        "ANI M2000",
        "OUT Y001",
        "OUT T20 K100",
        "OUT C235 K999999",
        "MOV H3081 D8420",
        "DMOV C235 D1100",
        "EDIV D1105 E7.5 D1110",
        "INCP D10",
        "END",
    ]
    bytecode = encode_fx3u_program(lines)
    # First two words match live-verified LD M1534 (0x2DFE) + OUT M1535 (0xCDFF)
    assert bytecode[:4] == bytes.fromhex("fe2d ffcd")
    assert bytecode.endswith(b"\x0f\x00")
    decoded = decode_fx3u_program(bytecode)
    assert decoded.unknown_count == 0
    assert decoded.mnemonics == [l for l in lines if not l.startswith("#")]


def test_encode_fx3u_extended_coil_and_timer_counter_rst_parity() -> None:
    # Live GX Works2 vectors from Easycon FX3UE:
    # RST C235 -> 0x000C 0x8EEB, RST T20 -> 0x000C 0x8614
    assert encode_fx3u_instruction("RST C235") == bytes.fromhex("0c00 eb8e")
    assert encode_fx3u_instruction("RST T20") == bytes.fromhex("0c00 1486")
    # Special relays M8000..M8255 use 2-word extended ops for OUT/SET/RST, 1-word for contacts
    assert encode_fx3u_instruction("OUT M8000") == bytes.fromhex("0200 008f")
    assert encode_fx3u_instruction("SET M8000") == bytes.fromhex("0300 008f")
    assert encode_fx3u_instruction("RST M8000") == bytes.fromhex("0400 008f")
    assert encode_fx3u_instruction("LD M8000") == bytes.fromhex("002f")
    # Extended S1000..S4095 uses 0x9C00.. via 2-word extended op
    assert encode_fx3u_instruction("SET S1000") == bytes.fromhex("0300 009c")
    # Non-float E* applied instructions (e.g. EI) stay 16-bit (even opcode)
    assert encode_fx3u_instruction("EI") == bytes.fromhex("1800")

    # Invalid coil targets should fail fast rather than emit bogus opcodes
    with pytest.raises(PlcProtocolError):
        encode_fx3u_instruction("OUT X000")
    with pytest.raises(PlcProtocolError):
        encode_fx3u_instruction("SET T20")

    # Full byte-for-byte round-trip against live backup if present
    backup_bin = Path("backups/easycon_fx3ue_original.bin")
    if backup_bin.exists():
        raw = trim_fx3u_ladder_bytes(backup_bin.read_bytes())
        prog = decode_fx3u_program(raw)
        assert prog.unknown_count == 0
        assert encode_fx3u_program(prog.mnemonics) == raw


def test_encode_fx3u_program_strips_inline_comments() -> None:
    raw = encode_fx3u_program([
        "# Header comment",
        "LD M10  # Cek sistem hidroponik",
        "OUT Y000 ; Nyalakan pompa AB Mix",
        "END # Akhir program",
    ])
    expected = encode_fx3u_program(["LD M10", "OUT Y000", "END"])
    assert raw == expected
