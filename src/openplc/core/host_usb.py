"""Cross-platform host USB discovery and access diagnostics (Windows, Linux, macOS)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from pydantic import BaseModel, Field

from openplc.core.pnp_windows import diagnose_omron_pnp_device, query_omron_pnp_devices


class HostUsbDevice(BaseModel):
    """OS-agnostic host USB device discovery record."""

    platform: str
    identifier: str
    name: str
    vid: int | None = None
    pid: int | None = None
    driver_service: str | None = None
    accessible_hint: bool = False
    error_code: int | None = None
    ready: bool = False
    diagnostics: str | None = None
    notes: list[str] = Field(default_factory=list)


def _read_sysfs_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def scan_linux_sysfs_usb(
    sysfs_root: Path = Path("/sys/bus/usb/devices"),
    dev_usb_root: Path = Path("/dev/bus/usb"),
    vid: int | None = None,
    pid: int | None = None,
) -> list[HostUsbDevice]:
    """Scan Linux sysfs USB entries and check /dev/bus/usb read/write permissions."""
    if not sysfs_root.exists():
        return []

    devices: list[HostUsbDevice] = []
    for entry in sorted(sysfs_root.iterdir()):
        if not entry.is_dir():
            continue
        vid_text = _read_sysfs_text(entry / "idVendor")
        pid_text = _read_sysfs_text(entry / "idProduct")
        if not vid_text or not pid_text:
            continue
        try:
            dev_vid = int(vid_text, 16)
            dev_pid = int(pid_text, 16)
        except ValueError:
            continue

        if vid is not None and dev_vid != vid:
            continue
        if pid is not None and dev_pid != pid:
            continue

        product = _read_sysfs_text(entry / "product") or "USB Device"
        manufacturer = _read_sysfs_text(entry / "manufacturer")
        busnum_str = _read_sysfs_text(entry / "busnum")
        devnum_str = _read_sysfs_text(entry / "devnum")

        driver_name: str | None = None
        for child in sorted(entry.iterdir()):
            drv_link = child / "driver"
            if drv_link.is_symlink():
                driver_name = drv_link.resolve().name
                break

        accessible = True
        notes: list[str] = []
        diag = "USB device node ready."

        if busnum_str and devnum_str:
            try:
                bus_int = int(busnum_str)
                dev_int = int(devnum_str)
                dev_node = dev_usb_root / f"{bus_int:03d}" / f"{dev_int:03d}"
                if dev_node.exists():
                    accessible = os.access(dev_node, os.R_OK | os.W_OK)
                    if not accessible:
                        diag = f"Permission denied on {dev_node} for current user."
                        notes.append(
                            f'Add udev rule: SUBSYSTEM=="usb", ATTRS{{idVendor}}=="{dev_vid:04x}", '
                            f'ATTRS{{idProduct}}=="{dev_pid:04x}", MODE="0660", GROUP="plugdev"'
                        )
            except ValueError:
                pass

        display_name = f"{manufacturer} {product}".strip() if manufacturer else product
        devices.append(
            HostUsbDevice(
                platform="linux",
                identifier=str(entry),
                name=display_name,
                vid=dev_vid,
                pid=dev_pid,
                driver_service=driver_name,
                accessible_hint=accessible,
                ready=accessible,
                diagnostics=diag,
                notes=notes,
            )
        )
    return devices


def _query_darwin_usb(vid: int | None = None, pid: int | None = None) -> list[HostUsbDevice]:
    """Best-effort macOS USB inspection via ioreg when libusb cannot open the device."""
    try:
        completed = subprocess.run(
            ["ioreg", "-p", "IOUSB", "-l", "-w", "0"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except Exception:
        return []
    if completed.returncode != 0 or not completed.stdout:
        return []

    devices: list[HostUsbDevice] = []
    vid_re = re.compile(r'"idVendor"\s*=\s*(\d+)')
    pid_re = re.compile(r'"idProduct"\s*=\s*(\d+)')
    name_re = re.compile(r'\+\-o\s+([^<\n]+)')

    blocks = completed.stdout.split("+-o ")
    for block in blocks[1:]:
        v_match = vid_re.search(block)
        p_match = pid_re.search(block)
        if not v_match or not p_match:
            continue
        dev_vid = int(v_match.group(1))
        dev_pid = int(p_match.group(1))
        if vid is not None and dev_vid != vid:
            continue
        if pid is not None and dev_pid != pid:
            continue
        n_match = name_re.search("+-o " + block)
        name = n_match.group(1).strip() if n_match else "USB Device"
        devices.append(
            HostUsbDevice(
                platform="darwin",
                identifier=f"IOUSB:{dev_vid:04X}:{dev_pid:04X}",
                name=name,
                vid=dev_vid,
                pid=dev_pid,
                accessible_hint=False,
                ready=False,
                diagnostics="Enumerated in macOS IORegistry; install libusb (brew install libusb) if backend is missing.",
            )
        )
    return devices


def query_host_usb_devices(
    vid: int | None = None,
    pid: int | None = None,
    platform_name: str | None = None,
) -> list[HostUsbDevice]:
    """Query host OS USB devices in an OS-agnostic manner."""
    plat = platform_name or sys.platform

    if plat == "win32":
        pnp_devices = query_omron_pnp_devices()
        results: list[HostUsbDevice] = []
        for pnp in pnp_devices:
            if vid is not None and pnp.vid != vid:
                continue
            if pid is not None and pnp.pid != pid:
                continue
            ready, summary, notes = diagnose_omron_pnp_device(pnp)
            results.append(
                HostUsbDevice(
                    platform="win32",
                    identifier=pnp.pnp_device_id,
                    name=pnp.name,
                    vid=pnp.vid,
                    pid=pnp.pid,
                    driver_service=pnp.service,
                    accessible_hint=ready,
                    error_code=pnp.error_code,
                    ready=ready,
                    diagnostics=summary,
                    notes=notes,
                )
            )
        return results

    if plat.startswith("linux"):
        return scan_linux_sysfs_usb(vid=vid, pid=pid)

    if plat == "darwin":
        return _query_darwin_usb(vid=vid, pid=pid)

    return []


def diagnose_usb_access_failure(
    vid: int,
    pid: int,
    usb_error: str | None = None,
    platform_name: str | None = None,
) -> str:
    """Return an actionable cross-platform diagnostic string when libusb cannot open a device."""
    plat = platform_name or sys.platform
    matches = query_host_usb_devices(vid=vid, pid=pid, platform_name=plat)
    prefix = f"USB access error ({usb_error}). " if usb_error else ""

    if matches:
        first = matches[0]
        notes = " ".join(first.notes)
        return f"{prefix}Device detected on {first.platform} ({first.identifier}). {first.diagnostics or ''} {notes}".strip()

    if plat == "win32":
        return (
            f"{prefix}No USB device found matching VID=0x{vid:04X}, PID=0x{pid:04X} in Windows PnP. "
            "Check cable/power and ensure WinUSB is bound via Zadig."
        ).strip()
    if plat.startswith("linux"):
        return (
            f"{prefix}No accessible USB device matching VID=0x{vid:04X}, PID=0x{pid:04X}. "
            f'Verify connection (`lsusb`) and udev rule: SUBSYSTEM=="usb", ATTRS{{idVendor}}=="{vid:04x}", '
            f'ATTRS{{idProduct}}=="{pid:04x}", MODE="0660", GROUP="plugdev".'
        ).strip()
    if plat == "darwin":
        return (
            f"{prefix}No accessible USB device matching VID=0x{vid:04X}, PID=0x{pid:04X} on macOS. "
            "Verify connection and ensure libusb is installed."
        ).strip()
    return f"{prefix}No USB device found matching VID=0x{vid:04X}, PID=0x{pid:04X}."
