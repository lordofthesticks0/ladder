"""Unit tests for OS-agnostic host USB discovery and raw probe capture preservation."""

from __future__ import annotations

import json
from pathlib import Path

from openplc.core.driver import PlcTransport
from openplc.core.host_usb import diagnose_usb_access_failure, scan_linux_sysfs_usb
from openplc.drivers.omron.cp1e import OmronCP1EDriver
from openplc.drivers.omron.usb_framing import OmronAbFraming


def test_scan_linux_sysfs_usb(tmp_path: Path) -> None:
    sysfs = tmp_path / "sys_bus_usb_devices"
    dev_root = tmp_path / "dev_bus_usb"
    usb_dev = sysfs / "1-2"
    usb_dev.mkdir(parents=True)

    (usb_dev / "idVendor").write_text("0590\n", encoding="utf-8")
    (usb_dev / "idProduct").write_text("005b\n", encoding="utf-8")
    (usb_dev / "manufacturer").write_text("OMRON\n", encoding="utf-8")
    (usb_dev / "product").write_text("OMRON-PLC\n", encoding="utf-8")
    (usb_dev / "busnum").write_text("1\n", encoding="utf-8")
    (usb_dev / "devnum").write_text("4\n", encoding="utf-8")

    results = scan_linux_sysfs_usb(sysfs_root=sysfs, dev_usb_root=dev_root, vid=0x0590, pid=0x005B)
    assert len(results) == 1
    assert results[0].platform == "linux"
    assert results[0].vid == 0x0590
    assert results[0].pid == 0x005B
    assert results[0].name == "OMRON OMRON-PLC"


def test_diagnose_usb_access_failure_cross_platform(monkeypatch) -> None:
    monkeypatch.setattr("openplc.core.host_usb.query_host_usb_devices", lambda **kwargs: [])

    linux_msg = diagnose_usb_access_failure(0x0590, 0x005B, platform_name="linux")
    assert "udev" in linux_msg
    assert "0590" in linux_msg

    mac_msg = diagnose_usb_access_failure(0x0590, 0x005B, platform_name="darwin")
    assert "macOS" in mac_msg

    win_msg = diagnose_usb_access_failure(0x0590, 0x005B, platform_name="win32")
    assert "Zadig" in win_msg


class UnrecognizedReplyTransport(PlcTransport):
    """Simulates a device returning raw non-0xAB bytes so unwrap fails."""

    def __init__(self, reply: bytes) -> None:
        self._open = False
        self.reply = reply

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 512) -> bytes:
        return self.reply


def test_probe_framing_preserves_raw_response_on_unwrap_error(tmp_path: Path) -> None:
    raw_reply = b"\xDE\xAD\xBE\xEF\x01\x02"
    driver = OmronCP1EDriver(transport=UnrecognizedReplyTransport(raw_reply))
    attempts = driver.probe_framing(
        profiles=(OmronAbFraming(),),
        capture_dir=tmp_path,
    )
    assert len(attempts) == 1
    assert attempts[0].success is False
    assert attempts[0].response_hex == "de ad be ef 01 02"
    assert attempts[0].error is not None

    capture_files = list(tmp_path.glob("cp1e_probe_*.json"))
    assert len(capture_files) == 1
    data = json.loads(capture_files[0].read_text(encoding="utf-8"))
    assert data["attempts"][0]["response_hex"] == "de ad be ef 01 02"
    assert "de ad be ef 01 02" in data["attempts"][0]["response_dump"]
