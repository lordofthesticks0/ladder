"""Windows Plug-and-Play (PnP) device discovery and driver diagnostics."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from typing import Any

from pydantic import BaseModel

_VID_PID_RE = re.compile(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})")

_POWERSHELL_QUERY = r"""
$ErrorActionPreference = 'SilentlyContinue'
$hvci = (Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard).SecurityServicesRunning
$entities = Get-CimInstance Win32_PnPEntity | Where-Object {
    $_.PNPDeviceID -match 'VID_0590' -or $_.Name -match 'OMRON|SYSMAC|PLC'
}
$results = foreach ($e in $entities) {
    $props = Get-PnpDeviceProperty -InstanceId $e.PNPDeviceID | Where-Object {
        $_.KeyName -in @(
            'DEVPKEY_Device_BusReportedDeviceDesc',
            'DEVPKEY_Device_DriverProvider',
            'DEVPKEY_Device_DriverVersion',
            'DEVPKEY_Device_DriverInfPath'
        )
    }
    $propMap = @{}
    foreach ($p in $props) {
        $propMap[$p.KeyName] = [string]$p.Data
    }
    [PSCustomObject]@{
        PNPDeviceID = $e.PNPDeviceID
        Name = $e.Name
        Status = $e.Status
        Service = $e.Service
        ConfigManagerErrorCode = $e.ConfigManagerErrorCode
        BusReportedDesc = $propMap['DEVPKEY_Device_BusReportedDeviceDesc']
        DriverProvider = $propMap['DEVPKEY_Device_DriverProvider']
        DriverVersion = $propMap['DEVPKEY_Device_DriverVersion']
        DriverInfPath = $propMap['DEVPKEY_Device_DriverInfPath']
        HvciRunning = ($hvci -contains 2)
    }
}
@($results) | ConvertTo-Json -Compress
"""


class WindowsPnpDevice(BaseModel):
    """Structured Windows PnP device record with driver readiness diagnosis."""

    pnp_device_id: str
    name: str
    status: str | None = None
    service: str | None = None
    error_code: int | None = None
    vid: int | None = None
    pid: int | None = None
    bus_reported_desc: str | None = None
    driver_provider: str | None = None
    driver_version: str | None = None
    driver_inf: str | None = None
    hvci_active: bool = False


def parse_vid_pid(pnp_device_id: str) -> tuple[int | None, int | None]:
    """Extract numeric (VID, PID) from a Windows PnP device instance ID."""
    match = _VID_PID_RE.search(pnp_device_id)
    if not match:
        return None, None
    return int(match.group(1), 16), int(match.group(2), 16)


def query_omron_pnp_devices() -> list[WindowsPnpDevice]:
    """Query Windows PnP for Omron / SYSMAC PLC devices.

    Returns an empty list on non-Windows platforms or if the query fails.
    """
    if sys.platform != "win32":
        return []

    completed = subprocess.run(
        ["powershell", "-NoProfile", "-Command", _POWERSHELL_QUERY],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if completed.returncode != 0:
        return []

    raw = completed.stdout.strip()
    if not raw:
        return []

    parsed: Any = json.loads(raw)
    if isinstance(parsed, dict):
        items = [parsed]
    elif isinstance(parsed, list):
        items = parsed
    else:
        return []

    devices: list[WindowsPnpDevice] = []
    for item in items:
        pnp_id = str(item.get("PNPDeviceID") or "")
        vid, pid = parse_vid_pid(pnp_id)
        err = item.get("ConfigManagerErrorCode")
        devices.append(
            WindowsPnpDevice(
                pnp_device_id=pnp_id,
                name=str(item.get("Name") or "Unknown Device"),
                status=item.get("Status"),
                service=item.get("Service"),
                error_code=int(err) if err is not None else None,
                vid=vid,
                pid=pid,
                bus_reported_desc=item.get("BusReportedDesc"),
                driver_provider=item.get("DriverProvider"),
                driver_version=item.get("DriverVersion"),
                driver_inf=item.get("DriverInfPath"),
                hvci_active=bool(item.get("HvciRunning", False)),
            )
        )
    return devices


def diagnose_omron_pnp_device(dev: WindowsPnpDevice) -> tuple[bool, str, list[str]]:
    """Return (ready_for_libusb, summary, remediation_notes) for a Windows PnP device."""
    service = (dev.service or "").upper()
    notes: list[str] = []

    if service in {"WINUSB", "LIBUSBK", "LIBUSB0"} and dev.error_code in (None, 0):
        return (
            True,
            f"Ready for direct USB communication via {dev.service}.",
            notes,
        )

    if service == "NSX_CUSB" and dev.error_code == 39:
        hvci_note = " while Windows Memory Integrity (HVCI) is active" if dev.hvci_active else ""
        summary = (
            f"Blocked by Windows driver Code 39 on legacy {dev.service} ({dev.driver_inf or 'oem.inf'}){hvci_note}."
        )
        notes.append(
            "Windows failed to load Omron's 2015 NSX_CUSB.sys driver (Code 39), so neither CX-Programmer nor libusb can open the device yet."
        )
        notes.append(
            "Recommended fix (keeps Memory Integrity ON): bind Microsoft's signed inbox WinUSB driver to USB\\VID_0590&PID_005B via Zadig (Options -> List All Devices -> OMRON SYSMAC PLC Device -> WinUSB -> Replace Driver)."
        )
        return False, summary, notes

    if dev.error_code not in (None, 0):
        summary = f"Windows reported device error Code {dev.error_code} on service '{dev.service or 'none'}'."
        notes.append("Inspect Device Manager or bind WinUSB via Zadig for direct libusb access.")
        return False, summary, notes

    summary = f"Bound to Windows driver '{dev.service or 'unknown'}' (not libusb/WinUSB)."
    notes.append(
        "Direct Python USB access via libusb requires WinUSB or libusbK; bind WinUSB via Zadig to use openplc directly."
    )
    return False, summary, notes
