# Omron CP1E-E20SDR-A Hardware Profile

## Hardware Summary

- **Manufacturer:** Omron
- **Series / Model:** `CP1E-E20SDR-A`
- **I/O Configuration:** 20 I/O points
  - **12 DC Inputs:** `CIO 0.00` – `CIO 0.11`
  - **8 Relay Outputs:** `CIO 100.00` – `CIO 100.07`
- **Power Supply:** AC power supply (`-A`)
- **Host Interface:** Built-in USB Type-B peripheral port (`USB\VID_0590&PID_005B`)
- **Observed Live Firmware:** `01.1E` (`FINS 05 01`)

## Detailed Protocol & Format Specs

- **Driver & OS Setup (WinUSB / HVCI, Linux `udev`, macOS):** [setup-and-drivers.md](setup-and-drivers.md)
- **USB Descriptors, Toolbus `0xAB` Framing & FINS Wire Traces:** [protocol-omron-usb-fins.md](protocol-omron-usb-fins.md)
- **User Memory (UM) & Ladder Bytecode (`03 06`):** [omron-cp1e-um-format.md](omron-cp1e-um-format.md)

## CP1E-E20SDR-A Memory Map & FINS Area Codes

Defined and bounds-checked in [memory_map.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/memory_map.py):

| Area | Aliases | Word Code | Bit Code | CP1E-E20 Range | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CIO` | `IO`, `IR` | `0xB0` | `0x30` | `0..6143` | Physical inputs `CIO 0.00–0.11`, Relay outputs `CIO 100.00–100.07` |
| `DM` | `D` | `0x82` | `0x02` | `0..2047` | Data Memory words |
| `WR` | `W` | `0xB1` | `0x31` | `0..99` | Work Area |
| `HR` | `H` | `0xB2` | `0x32` | `0..49` | Holding Relay Area (retained) |
| `AR` | `A` | `0xB3` | `0x33` | `0..753` | Auxiliary Area (system status & flags) |
| `TIM` / `CNT` | `T`, `C` | `0x89` | `0x09` | `0..255` | Timer/Counter PV (`0x89`) & completion flags (`0x09`) |

## Live Baseline Readings Observed

- `uv run openplc omron info`: `model="CP1E-E20SDR-A"`, `firmware_version="01.1E"`, `series="CP1E"`
- `uv run openplc omron status`: `mode="run"`, `fatal_error=false`, `non_fatal_error=false`, `status_byte=0x01`
- `uv run openplc omron read CIO 0 --count 1`: `0x0001` (`[1]`, input `CIO 0.00` active)
- `uv run openplc omron read CIO 100 --count 1`: `0x0000` (`[0]`, output `CIO 100.00` OFF under inverted ladder)
- `uv run openplc omron read DM 0 --count 4`: `[36799, 8515, 39340, 42502]` (`0x8FBF`, `0x2143`, `0x99AC`, `0xA606`)
- `uv run openplc omron ladder`:
  - Original backup (`backups/cp1e_original.bin`, SHA-256 `c22f88a048bfe9a1692759f5666e9eb939672ae4fcd06dfb9559d8966993b06b`): `LD CIO 0.00` (`0x80811801`) → `OUT CIO 100.00` (`0xC0C118C9`) → `END(001)` (`0xC09220E0`)
  - Current live inverted ladder: `LD NOT CIO 0.00` (`0x80851801`) → `OUT CIO 100.00` (`0xC0C118C9`) → `END(001)` (`0xC09220E0`) (`|--[/ CIO 0.00 ]--( CIO 100.00 )--|`)
