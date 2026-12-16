"""Unit tests for Omron FINS frame encoding/decoding and CP1E memory map bounds."""

import pytest

from openplc.core.driver import PlcProtocolError
from openplc.core.models import PlcMode
from openplc.drivers.omron.fins import (
    FinsHeader,
    build_controller_data_read,
    build_controller_status_read,
    build_forced_set_reset,
    build_forced_set_reset_cancel,
    build_memory_area_read,
    build_memory_area_write,
    build_program_area_write,
    build_run,
    build_stop,
    decode_word_values,
    parse_controller_data_read,
    parse_controller_status_read,
    parse_fins_response,
)
from openplc.drivers.omron.memory_map import validate_cp1e_address


def test_fins_header_roundtrip() -> None:
    hdr = FinsHeader(da1=0x02, sa1=0x0A, sid=0x42)
    raw = hdr.to_bytes()
    assert len(raw) == 10
    assert raw == bytes([0x80, 0x00, 0x02, 0x00, 0x02, 0x00, 0x00, 0x0A, 0x00, 0x42])
    assert FinsHeader.from_bytes(raw) == hdr


def test_build_fins_commands() -> None:
    hdr = FinsHeader(sid=0x05)
    assert build_controller_data_read(hdr) == hdr.to_bytes() + b"\x05\x01"
    assert build_controller_data_read(hdr, detail=0x00) == hdr.to_bytes() + b"\x05\x01\x00"
    assert build_controller_status_read(hdr) == hdr.to_bytes() + b"\x06\x01"
    assert build_memory_area_read(0x82, 100, count=2, bit=0, header=hdr) == (
        hdr.to_bytes() + bytes([0x01, 0x01, 0x82, 0x00, 0x64, 0x00, 0x00, 0x02])
    )
    assert build_memory_area_write(0x82, 10, [0x1234, 0xABCD], header=hdr) == (
        hdr.to_bytes() + bytes([0x01, 0x02, 0x82, 0x00, 0x0A, 0x00, 0x00, 0x02, 0x12, 0x34, 0xAB, 0xCD])
    )
    assert build_run(PlcMode.MONITOR, header=hdr) == hdr.to_bytes() + bytes([0x04, 0x01, 0xFF, 0xFF, 0x02])
    assert build_stop(header=hdr) == hdr.to_bytes() + bytes([0x04, 0x02])


def test_parse_controller_data_read_and_status() -> None:
    hdr = FinsHeader(icf=0xC0, sid=0x07).to_bytes()
    model = b"CP1E-E20SDR-A       "
    version = b"V1.20               "
    raw_0501 = hdr + bytes([0x05, 0x01, 0x00, 0x00]) + model + version
    resp_0501 = parse_fins_response(raw_0501, expected_mrc=0x05, expected_src=0x01, expected_sid=0x07)
    info = parse_controller_data_read(resp_0501)
    assert info.model == "CP1E-E20SDR-A"
    assert info.firmware_version == "V1.20"
    assert info.series == "CP1E"

    raw_0601 = hdr + bytes([0x06, 0x01, 0x00, 0x00, 0x01, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
    resp_0601 = parse_fins_response(raw_0601, expected_mrc=0x06, expected_src=0x01, expected_sid=0x07)
    status = parse_controller_status_read(resp_0601)
    assert status.mode == PlcMode.MONITOR
    assert not status.fatal_error
    assert not status.non_fatal_error


def test_parse_fins_error_end_code() -> None:
    hdr = FinsHeader(icf=0xC0, sid=0x01).to_bytes()
    raw_err = hdr + bytes([0x01, 0x01, 0x11, 0x03])
    with pytest.raises(PlcProtocolError, match="Address range error"):
        parse_fins_response(raw_err, expected_mrc=0x01, expected_src=0x01, expected_sid=0x01)


def test_decode_word_values() -> None:
    assert decode_word_values(b"\x00\x2A\x12\x34", 2) == [42, 0x1234]


def test_cp1e_memory_bounds_validation() -> None:
    spec, code = validate_cp1e_address("D", 0, count=10)
    assert spec.canonical_name == "DM"
    assert code == 0x82

    spec_bit, bit_code = validate_cp1e_address("CIO", 100, bit=7, is_bit=True)
    assert spec_bit.canonical_name == "CIO"
    assert bit_code == 0x30

    with pytest.raises(PlcProtocolError, match="out of range"):
        validate_cp1e_address("DM", 2048)

    with pytest.raises(PlcProtocolError, match="exceeds"):
        validate_cp1e_address("WR", 95, count=10)

    with pytest.raises(PlcProtocolError, match="Bit offset"):
        validate_cp1e_address("CIO", 0, bit=16, is_bit=True)


def test_build_program_area_write_and_force_commands() -> None:
    hdr = FinsHeader(sid=0x09)
    wr = build_program_area_write(offset=256, data=b"\x01\x02\x03\x04", is_last=True, header=hdr)
    assert wr == hdr.to_bytes() + bytes.fromhex("03 07 ff ff 00 00 01 00 80 04 01 02 03 04")

    with pytest.raises(PlcProtocolError, match="multiple of 4"):
        build_program_area_write(offset=2, data=b"\x01\x02\x03\x04", header=hdr)

    force_on = build_forced_set_reset(area_code=0x30, word=0, bit=0, spec=0x0001, header=hdr)
    assert force_on == hdr.to_bytes() + bytes.fromhex("23 01 00 01 00 01 30 00 00 00")

    cancel = build_forced_set_reset_cancel(header=hdr)
    assert cancel == hdr.to_bytes() + bytes.fromhex("23 02")
