"""Unit tests for self-contained driver capabilities and Ladder IR round-trips."""

from __future__ import annotations

import pytest

from ladder.core.driver import PlcProtocolError
from ladder.core.ladder_ir import LadderNode, LadderProgram, LadderRung
from ladder.core.registry import registry
from ladder.drivers.easycon.fx3ue import EasyconFX3UEDriver
from ladder.drivers.easycon.program import (
    decode_fx3u_program,
    encode_fx3u_program,
    fx3u_to_ladder_program,
    ladder_program_to_fx3u_mnemonics,
)
from ladder.drivers.omron.cp1e import OmronCP1EDriver
from ladder.drivers.omron.um import (
    decode_cp1e_um,
    encode_cp1e_cio_instruction,
    ladder_program_to_cp1e_words,
    patch_cp1e_um_program,
    um_to_ladder_program,
    verify_cp1e_um_checksums,
)
from ladder.drivers.openplc.driver import OpenPlcDriver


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
    words[61] = 0x004E6577
    words[62] = 0x0050726F
    words[63] = 0x00677261
    words[64] = 0x006D3100
    words[74] = 0xC0DE26F0
    words[75] = 0x82140100
    words[76] = 0x82940000
    words[77] = 0x80811801
    words[78] = 0xC0C118C9
    words[79] = 0xC09220E0
    words[80] = 0x8014DEAD
    words[81] = 0x8094DEAD
    words[82] = 0xC05E0004
    words[83] = 0xC05E06F4
    return b"".join(w.to_bytes(4, "big") for w in words)


def test_all_drivers_publish_self_contained_capabilities() -> None:
    drivers = registry.list_drivers()
    names = {d.name for d in drivers}
    assert {"omron_cp1e", "easycon_fx3ue", "openplc"}.issubset(names)

    for drv_cls in (OmronCP1EDriver, EasyconFX3UEDriver, OpenPlcDriver):
        caps = drv_cls.capabilities()
        assert caps.driver_name == drv_cls.name
        assert len(caps.memory_areas) > 0
        assert len(caps.instructions) > 0
        assert len(caps.connection_fields) > 0


def test_omron_cp1e_cio_encode_decode_roundtrip_low_and_high_bytes() -> None:
    for mnem in ("LD", "LD NOT", "OUT"):
        for ch, bit in ((0, 0), (0, 7), (0, 8), (0, 15), (100, 0), (100, 11)):
            word = encode_cp1e_cio_instruction(mnem, f"CIO {ch}.{bit:02d}")
            base_um = bytearray(_build_cp1e_um_fixture())
            # Replace w77 with our encoded word and verify decode
            base_um[77 * 4 : 78 * 4] = word.to_bytes(4, "big")
            patched = patch_cp1e_um_program(
                _build_cp1e_um_fixture(),
                [
                    word,
                    encode_cp1e_cio_instruction("OUT", "CIO 100.00"),
                    encode_cp1e_cio_instruction("END(001)"),
                ],
            )
            assert verify_cp1e_um_checksums(patched)
            decoded = decode_cp1e_um(patched)
            assert decoded.mnemonics[0] == f"{mnem} CIO {ch}.{bit:02d}"
            break  # 1st case tests UM slot; check all bit math via UM roundtrip below

    # Verify every channel/bit combination encodes/decodes accurately
    for ch, bit in ((0, 0), (0, 7), (0, 8), (0, 15), (100, 5), (100, 14)):
        w_ld = encode_cp1e_cio_instruction("LD", f"CIO {ch}.{bit:02d}")
        w_out = encode_cp1e_cio_instruction("OUT", f"CIO {ch}.{bit:02d}")
        patched = patch_cp1e_um_program(
            _build_cp1e_um_fixture(),
            [w_ld, w_out, encode_cp1e_cio_instruction("END(001)")],
        )
        decoded = decode_cp1e_um(patched)
        assert decoded.mnemonics == [f"LD CIO {ch}.{bit:02d}", f"OUT CIO {ch}.{bit:02d}", "END(001)"]


def test_omron_cp1e_um_ladder_ir_roundtrip_and_slot_guard() -> None:
    um_bytes = _build_cp1e_um_fixture()
    ir = um_to_ladder_program(decode_cp1e_um(um_bytes))
    assert ir.driver == "omron_cp1e"
    assert len(ir.rungs) == 1
    assert ir.rungs[0].nodes[0].operand == "CIO 0.00"
    assert ir.rungs[0].nodes[1].operand == "CIO 100.00"

    # Flip contact to LD NOT and patch UM safely
    ir.rungs[0].nodes[0].variant = "negated"
    ir.rungs[0].nodes[0].mnemonic = "LD NOT"
    mnems, words = ladder_program_to_cp1e_words(ir)
    assert mnems == ["LD NOT CIO 0.00", "OUT CIO 100.00", "END(001)"]

    patched = patch_cp1e_um_program(um_bytes, words)
    assert verify_cp1e_um_checksums(patched)
    assert decode_cp1e_um(patched).mnemonics == mnems

    # Adding an extra rung changes slot length and must raise fixed-slot safety error
    with pytest.raises(PlcProtocolError, match="fixed-slot safety guard"):
        patch_cp1e_um_program(um_bytes, words + [words[0]])


def test_easycon_fx3ue_ladder_ir_roundtrip_with_branches_and_blocks() -> None:
    src_mnemonics = [
        "LD X000",
        "OR M10",
        "ANI X001",
        "OUT Y000",
        "LD M8000",
        "MOV K42 D100",
        "OUT T20 K100",
        "END",
    ]
    bytecode = encode_fx3u_program(src_mnemonics)
    info = decode_fx3u_program(bytecode)
    assert info.unknown_count == 0

    ir = fx3u_to_ladder_program(info)
    assert ir.driver == "easycon_fx3ue"
    assert len(ir.rungs) == 2
    assert [n.operand for n in ir.rungs[0].nodes] == ["X000", "M10", "X001", "Y000"]
    assert ir.rungs[0].nodes[1].branch == 1

    drv = EasyconFX3UEDriver()
    compiled = drv.compile_ladder_ir(ir)
    assert compiled.valid is True
    assert compiled.size_bytes is not None and compiled.size_bytes > 0

    re_mnemonics = ladder_program_to_fx3u_mnemonics(ir)
    re_bytecode = encode_fx3u_program(re_mnemonics)
    re_decoded = decode_fx3u_program(re_bytecode)
    assert re_decoded.unknown_count == 0
    assert re_decoded.mnemonics[-1] == "END"

    # Empty operand should produce validation error in compile_ladder_ir
    bad_prog = LadderProgram(
        driver="easycon_fx3ue",
        rungs=[
            LadderRung(
                id="r0",
                index=0,
                nodes=[LadderNode(id="n0", kind="contact", mnemonic="LD", operand="")],
            )
        ],
    )
    bad_res = drv.compile_ladder_ir(bad_prog)
    assert bad_res.valid is False
    assert bad_res.errors
