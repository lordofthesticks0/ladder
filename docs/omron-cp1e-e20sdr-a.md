# Omron CP1E-E20SDR-A

## Hardware Summary

- **Manufacturer:** Omron
- **Series / Model:** CP1E-E20SDR-A (20 I/O points: 12 DC inputs `CIO 0.00–0.11`, 8 relay outputs `CIO 100.00–100.07`, AC power supply, built-in USB Type-B peripheral port)
- **Host Interface:** USB (`USB\VID_0590&PID_005B`)

## Initial Windows Enumeration & Findings

- **Friendly Name:** `OMRON SYSMAC PLC Device`
- **Bus Reported Description:** `OMRON-PLC`
- **Instance ID:** `USB\VID_0590&PID_005B\5&262C6D84&0&1`
- **Bound Driver Service:** `NSX_CUSB` (`oem56.inf`, Driver Version `1.0.7.0`, dated `2015-05-14`)
- **Observed Status:** `Error` (`ConfigManagerErrorCode: 39`, `ProblemStatus: 3221225595`)
- **Host Security State:** Windows Memory Integrity / HVCI is active (`SecurityServicesRunning: {2}`).
- **CX-Programmer State:** Checked open `CX-Programmer` window — currently idle at an empty offline workspace (no project loaded, no active online connection).

### Why Code 39 Happens & Clean Resolution (Keep HVCI Enabled)

Omron's legacy `NSX_CUSB.sys` (2015) fails to load on Windows 11 systems with **Memory Integrity (HVCI)** enabled, resulting in **Code 39**. Because `NSX_CUSB` fails to initialize, neither CX-Programmer nor user-space `libusb` can open the USB interface until a signed, HVCI-compatible driver is bound.

**Recommended setup (preserves Windows Memory Integrity):**
1. Download/launch **Zadig** (`zadig.akeo.ie`) and approve its Administrator UAC prompt.
2. Enable **Options → List All Devices**.
3. Select **OMRON SYSMAC PLC Device** (`0590:005B`).
4. Choose Microsoft's signed inbox **WinUSB** driver as the target and click **Replace Driver**.
5. Verify readiness with:
   ```powershell
   uv run openplc discover
   uv run openplc omron inspect
   ```
6. Run read-only protocol framing probes:
   ```powershell
   uv run openplc omron probe
   ```

> **Note:** Replacing `NSX_CUSB` with `WinUSB` enables direct user-space communication via `openplc` (`pyusb` + `libusb-package`). If you later need CX-Programmer to use Omron's driver again, you can uninstall the WinUSB driver in Device Manager (with "Attempt to remove the driver for this device" checked) or reinstall `Omrcomusb.inf` on a compatible host.

## CP1E-E20SDR-A Memory Map & FINS Area Codes

| Area | Aliases | Word Code | Bit Code | CP1E-E20 Range | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CIO` | `IO`, `IR` | `0xB0` | `0x30` | `0..6143` | Inputs `CIO 0.00–0.11`, Relay outputs `CIO 100.00–100.07` |
| `DM` | `D` | `0x82` | `0x02` | `0..2047` | Data Memory words |
| `WR` | `W` | `0xB1` | `0x31` | `0..99` | Work Area |
| `HR` | `H` | `0xB2` | `0x32` | `0..49` | Holding Relay Area |
| `AR` | `A` | `0xB3` | `0x33` | `0..753` | Auxiliary Area |
| `TIM` / `CNT` | `T`, `C` | `0x89` | `0x09` | `0..255` | Timer/Counter PV & flags |

## USB Framing Notes (`0xAB` Wrapper)

Once `WinUSB` is bound, `openplc omron probe` sends **read-only** FINS `05 01` (Controller Data Read) frames wrapped across candidate `0xAB` USB header profiles (`ab_len16_be`, `ab_len16_be_csum`, `ab_len16_le`, `ab_len8`, and `raw_fins`) and writes structured hex logs to `captures/` so we can confirm the exact wire framing returned by this CP1E-E20SDR-A firmware.
