"""Unit tests for Omron USB framing profiles."""

import pytest

from openplc.core.driver import PlcProtocolError
from openplc.drivers.omron.usb_framing import (
    OmronAbFraming,
    RawFinsFraming,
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
