# Setup & Cross-Platform USB Drivers

`openplc` runs on **Python 3.11+** (tested on **CPython 3.12.16**) and uses `pyusb` + `libusb` (`libusb-package`) so user-space USB communication works consistently across **Windows, Linux, and macOS**.

## 1. Python Environment Setup (`uv`)

```bash
uv sync --python 3.12
```

This creates `.venv`, resolves locked dependencies from `uv.lock`, and installs the `openplc` and `openplc-mcp` console entry points.

Quick sanity check:

```bash
uv run openplc discover
uv run openplc omron inspect
```

---

## 2. Windows Setup (`WinUSB` with Memory Integrity / HVCI Enabled)

### Why Omron's Legacy Driver Fails on Modern Windows 11

On Windows 11 systems with **Memory Integrity (HVCI)** active (`Win32_DeviceGuard.SecurityServicesRunning` contains `2`), Omron's legacy `NSX_CUSB.sys` kernel driver (`oem56.inf`, v`1.0.7.0`, dated `2015-05-14`) fails to load with **Device Manager Code 39** (`0xC000007B`). While that happens, only `\Driver\ACPI` and `\Driver\USBHUB3` load on the device node, blocking both CX-Programmer and `libusb`.

**Do not disable Memory Integrity (HVCI).** Instead, bind Microsoft's signed inbox **WinUSB** driver directly to the PLC's USB device (`VID_0590&PID_005B`).

### Binding WinUSB via Zadig

1. Install **Zadig** (e.g. `winget install --id akeo.ie.Zadig --exact`) and launch it as Administrator.
2. Open **Options → List All Devices**.
3. In the device dropdown, select **`OMRON-PLC`** (or **`OMRON SYSMAC PLC Device`**) and verify the USB ID fields show **`0590`** and **`005B`**.
4. Confirm the target driver box says **`WinUSB`** (e.g. `v6.1.7600.16385`).
5. Click **Replace Driver** and wait for `The driver was installed successfully.`
6. Verify with `openplc`:
   ```powershell
   uv run openplc discover
   uv run openplc omron inspect
   ```
   Expected result: `Service: WinUSB`, `Ready: YES`, `Accessible (libusb): True`, with Bulk IN (`0x82`) and Bulk OUT (`0x01`).

### Reverting to Omron's Driver (Optional)

If you later want to use CX-Programmer with Omron's driver on a host where `NSX_CUSB.sys` is supported:

1. Open **Device Manager → Universal Serial Bus devices → OMRON-PLC**.
2. Right-click → **Uninstall device**, check **Attempt to remove the driver for this device**, and unplug/replug the USB cable.

---

## 3. Linux Setup (`udev` Rules)

On Linux, `libusb` opens the device node under `/dev/bus/usb/<bus>/<dev>` directly with no kernel driver replacement required. If non-root users hit permission errors, `openplc discover` checks `/sys/bus/usb/devices` and `/dev/bus/usb` permissions and prints the required `udev` rule.

Create `/etc/udev/rules.d/99-omron-plc.rules`:

```text
SUBSYSTEM=="usb", ATTRS{idVendor}=="0590", ATTRS{idProduct}=="005b", MODE="0660", GROUP="plugdev"
```

Reload rules and replug the PLC:

```bash
sudo udevadm control --reload-rules
sudo udevadm trigger
```

Ensure your user belongs to `plugdev` (`sudo usermod -aG plugdev "$USER"`).

---

## 4. macOS Setup (`libusb`)

`libusb-package` bundles a `libusb` dylib on supported platforms; if needed, install `libusb` via Homebrew:

```bash
brew install libusb
```

When `libusb` cannot enumerate the device, `openplc` falls back to `ioreg -p IOUSB -l -w 0` via `core/host_usb.py` to report whether the PLC is visible at the OS IORegistry level.
