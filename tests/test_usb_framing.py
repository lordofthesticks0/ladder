"""Unit tests for Omron USB framing profiles."""

import pytest

from openplc.core.driver import PlcProtocolError
from openplc.drivers.omron.usb_framing import (
    HostLinkFraming,
    OmronAbFraming,
    OmronToolbusFraming,
    RawFinsFraming,
    build_host_link_command,
    build_read_only_probe_plan,
)


def test_ab_framing_roundtrip_without_checksum() -> None:
    framing = OmronAbFraming(use_checksum=False)
    payload = b"\x80\x00\x02\x00\x00\x00\x00\x01\x00\x01\x05\x01\x00"
    wrapped = framing.wrap(payload)
    assert wrapped[:4] == b"\xAB\x00\x00\x0D"
    assert framing.unwrap(wrapped) == payload


def test_ab_framing_roundtrip_with_checksum() -> None:
    framing = OmronAbFraming(name="ab_len16_be_csum", use_checksum=True)
    payload = b"\x80\x00\x02\x00\x00\x00\x00\x01\x00\x01\x06\x01"
    wrapped = framing.wrap(payload)
    assert framing.unwrap(wrapped) == payload

    tampered = bytearray(wrapped)
    tampered[-1] ^= 0xFF
    with pytest.raises(PlcProtocolError, match="checksum mismatch"):
        framing.unwrap(bytes(tampered))


def test_ab_framing_rejects_bad_magic_and_truncation() -> None:
    framing = OmronAbFraming()
    with pytest.raises(PlcProtocolError, match="magic"):
        framing.unwrap(b"\xAA\x00\x00\x02\x01\x02")
    with pytest.raises(PlcProtocolError, match="Truncated"):
        framing.unwrap(b"\xAB\x00\x00\x0A\x01\x02")


def test_raw_fins_passthrough_and_probe_plan() -> None:
    raw = RawFinsFraming()
    assert raw.unwrap(raw.wrap(b"\x05\x01")) == b"\x05\x01"

    plan = build_read_only_probe_plan()
    assert len(plan) >= 4
    assert all(len(frame) > 0 for _, frame in plan)


def test_toolbus_framing_matches_live_cp1e_capture() -> None:
    framing = OmronToolbusFraming(
        name="toolbus_p2_sum_all",
        length_offset=2,
        checksum_mode="sum16_be_all",
    )
    fins_req = bytes.fromhex("80 00 02 00 00 00 00 00 00 02 05 01")
    wrapped = framing.wrap(fins_req)
    assert wrapped == bytes.fromhex("ab 00 0e 80 00 02 00 00 00 00 00 00 02 05 01 01 43")
    assert framing.unwrap(wrapped) == fins_req

    live_reply = bytes.fromhex(
        "ab 00 ae c0 00 02 00 00 00 00 00 00 02 05 01 00 00 43 50 31 45 2d 45 32 30 53 44 52 2d 41 "
        "20 20 20 20 20 20 20 30 31 2e 31 45 00 00 00 00 00 30 31 2e 31 45 00 00 00 00 00 00 00 00 "
        "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 01 00 00 00 00 00 00 00 00 00 00 00 00 00 "
        "00 00 00 00 01 01 08 00 04 02 08 00 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 "
        "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 "
        "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 08 5b"
    )
    unwrapped = framing.unwrap(live_reply)
    assert len(unwrapped) == 172
    assert unwrapped[10:14] == bytes([0x05, 0x01, 0x00, 0x00])


def test_host_link_command_fcs() -> None:
    cmd = build_host_link_command("@00MS")
    assert cmd.endswith(b"*\r")
    framing = HostLinkFraming()
    assert framing.unwrap(cmd) == b"@00MS"
