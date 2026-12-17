"""Unit tests for Easycon FX3UE protocol framing, checksums, status/info decoding, and memory map."""

import pytest

from openplc.core.driver import PlcProtocolError
from openplc.core.models import PlcMode, TransportType
from openplc.drivers.easycon.memory_map import (
    compute_e00_bit_address,
    compute_e00_word_address,
    parse_device_address,
)
from openplc.drivers.easycon.protocol import (
    build_device_read,
    build_device_write,
    build_enq,
    build_fx_frame,
    build_legacy_read,
    build_program_read,
    compute_fx_checksum,
    decode_dwords_le,
    decode_enet_socket_table,
    decode_plc_info,
    decode_plc_status,
    decode_words_le,
    parse_fx_response,
)


def test_fx_checksum_and_live_e00_capture() -> None:
    # Live capture framing: read D8000..D8001 (4 bytes at 0x8000)
    tx = build_device_read(0x8000, 4)
    assert tx == bytes.fromhex("82 45 30 30 38 30 30 30 30 34 03 44 34")
    assert compute_fx_checksum(b"E00800004\x03") == "D4"

    rx = bytes.fromhex("02 43 38 30 30 46 46 35 45 03 45 34")
    payload = parse_fx_response(rx)
    assert payload == bytes.fromhex("C8 00 FF 5E")
    assert decode_words_le(payload, 2) == [200, 24319]


def test_live_e01_capture_and_command_builders() -> None:
    # Read first 16 bytes of ladder at 0x805C
    tx = build_program_read(0x805C, 16)
    assert tx == bytes.fromhex("82 45 30 31 38 30 35 43 31 30 03 45 41")

    rx = build_fx_frame(b"0434FAFF64580AC8FCFF6F5814C828C8", stx=0x02)
    assert parse_fx_response(rx) == bytes.fromhex("04 34 FA FF 64 58 0A C8 FC FF 6F 58 14 C8 28 C8")

    assert build_enq() == b"\x05"
    assert build_legacy_read(0x0E00, 4).startswith(b"\x8200E0004\x03")
    e10 = build_device_write(0x4000, b"\x34\x12")
    assert e10.startswith(b"\x82E104000023412\x03")


def test_parse_fx_response_errors() -> None:
    assert parse_fx_response(b"\x06") == b""
    with pytest.raises(PlcProtocolError, match="NAK"):
        parse_fx_response(b"\x15")
    with pytest.raises(PlcProtocolError, match="checksum mismatch"):
        parse_fx_response(bytes.fromhex("02 43 38 30 30 46 46 35 45 03 46 46"))
    with pytest.raises(PlcProtocolError, match="STX 0x02"):
        parse_fx_response(bytes.fromhex("82 43 38 30 30 03 43 30"))
    with pytest.raises(PlcProtocolError, match="address must be in 0x8000"):
        build_program_read(0x7000, 16)


def test_decode_plc_info_status_and_enet_table() -> None:
    d8000 = [0] * 512
    d8000[0] = 200
    d8000[1] = 24319
    d8000[2] = 32
    d8000[10] = 10
    d8000[11] = 10
    d8000[12] = 10
    d8000[13:20] = [50, 10, 16, 16, 12, 2026, 3]
    d8000[63] = 6399
    d8000[69] = 32000
    d8000[380], d8000[381] = 0x010A, 0xC0A8
    d8000[382], d8000[383] = 0xFF00, 0xFFFF
    d8000[384], d8000[385] = 0x0101, 0xC0A8
    d8000[400], d8000[405], d8000[406] = 0x3071, 0x4400, 0xFF05
    d8000[413] = 4
    d8000[415], d8000[416], d8000[417] = 0x9820, 0x4C01, 0xE001
    d8000[418] = 911
    d8000[419], d8000[420], d8000[439] = 19, 0x3081, 19

    info = decode_plc_info(d8000, transport=TransportType.ETHERNET_TCP)
    assert info.vendor == "Easycon"
    assert info.model == "FX3UE"
    assert info.firmware_version == "3.19"
    assert info.metadata["program_capacity_steps"] == 32000
    assert info.metadata["ip_address"] == "192.168.1.10"
    assert info.metadata["subnet_mask"] == "255.255.255.0"
    assert info.metadata["gateway"] == "192.168.1.1"
    assert info.metadata["mac_address"] == "E0:01:4C:01:98:20"
    assert info.metadata["rtc"] == "2026-12-16 16:10:50"

    m8000 = bytearray(64)
    m8000[0] = 0x09  # M8000 (RUN) + M8003
    m8000[7] = 0x80  # M8063 (ENET non-fatal)
    status = decode_plc_status(d8000, bytes(m8000))
    assert status.mode == PlcMode.RUN
    assert status.fatal_error is False
    assert status.non_fatal_error is True
    assert status.error_code == 6399
    assert "D8418=911" in (status.message or "")

    # Live W5500 socket table captured from E01 0x8000 overread (+0x60..+0xBF)
    overread = bytes(0x60) + bytes.fromhex(
        "7a00e8110a01a8c000ffffff0101a8c0"
        "0000100300000001b415000000000000"
        "00b41500000000000000b41500000000"
        "000000b41500000000000000b4150000"
        "0000000000f60100000000000000b715"
        "000000007b0000b41500000000000000"
    )
    table = decode_enet_socket_table(overread)
    assert table["ip_address"] == "192.168.1.10"
    assert table["subnet_mask"] == "255.255.255.0"
    assert table["gateway"] == "192.168.1.1"
    assert table["sockets"][0]["local_port"] == 5556
    assert table["sockets"][5]["local_port"] == 502
    assert table["sockets"][6]["local_port"] == 5559
    assert table["sockets"][6]["dest_port"] == 123
    assert table["sockets"][7]["local_port"] == 5556


def test_memory_map_addressing_and_validation() -> None:
    assert compute_e00_word_address("D", 0, 2) == (compute_e00_word_address("D", 0, 2)[0], 0x4000, 4)
    assert compute_e00_word_address("D", 8000, 1)[1:] == (0x8000, 2)
    assert compute_e00_word_address("SD", 8013, 1)[1:] == (0x801A, 2)
    assert compute_e00_word_address("C", 235, 1)[1:] == (0x0C8C, 4)
    assert decode_dwords_le(bytes.fromhex("0b 00 00 00"), 1) == [11]

    assert compute_e00_bit_address("M", 10)[1:] == (0x8801, 2)
    assert compute_e00_bit_address("M", 8000)[1:] == (0x8C00, 0)
    assert compute_e00_bit_address("CC", 235)[1:] == (0x92FD, 3)

    assert parse_device_address("X007") == ("X", 7)
    assert parse_device_address("X010") == ("X", 8)
    assert parse_device_address("Y001") == ("Y", 1)
    assert parse_device_address("M8013") == ("SM", 8013)
    assert parse_device_address("C235") == ("C32", 235)

    with pytest.raises(PlcProtocolError, match="octal"):
        parse_device_address("X008")
    with pytest.raises(PlcProtocolError, match="read-only"):
        compute_e00_bit_address("X", 0, for_write=True)
    with pytest.raises(PlcProtocolError, match="out of range"):
        compute_e00_word_address("D", 9000)


def test_gxworks2_write_and_control_frames_match_live_captures() -> None:
    from openplc.drivers.easycon.protocol import (
        FX_PROGRAM_WRITE_MODE_ADDR,
        FX_REMOTE_RUN_ENABLE_ADDR,
        FX_REMOTE_RUN_EXEC_ADDR,
        FX_REMOTE_STOP_ADDR,
        build_force_off,
        build_force_on,
        build_online_write_end,
        build_param_commit,
        build_program_commit,
        build_program_erase,
        build_program_write,
    )

    # Verified live against GX Works2 + Easycon FX3UE (192.168.1.10:5556)
    assert build_force_on(FX_PROGRAM_WRITE_MODE_ADDR) == b"\x82E77660\x0352"
    assert build_force_off(FX_PROGRAM_WRITE_MODE_ADDR) == b"\x82E87660\x0353"
    assert build_force_on(FX_REMOTE_STOP_ADDR).startswith(b"\x82E72560\x03")
    assert build_force_off(FX_REMOTE_STOP_ADDR).startswith(b"\x82E82560\x03")
    assert build_force_on(FX_REMOTE_RUN_ENABLE_ADDR).startswith(b"\x82E72360\x03")
    assert build_force_on(FX_REMOTE_RUN_EXEC_ADDR).startswith(b"\x82E72460\x03")
    assert build_program_erase() == b"\x82F71805C1FD5C0FF\x0380"
    assert build_param_commit() == b"\x82E67\x03B5"
    assert build_program_commit() == b"\x82B\x0345"
    assert build_online_write_end() == b"\x82EEA2001FFFF\x03A9"

    e11 = build_program_write(0x805C, bytes.fromhex("fe2d ffcd 0f00"))
    assert e11.startswith(b"\x82E11805C06FE2DFFCD0F00\x03")
    with pytest.raises(PlcProtocolError, match="0x8000"):
        build_program_write(0x7FFE, b"\x0f\x00")
