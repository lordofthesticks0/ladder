# Omron CP1E-E20SDR-A

## Hardware Summary

- **Manufacturer:** Omron
- **Series / Model:** CP1E-E20SDR-A (20 I/O points: 12 DC inputs `CIO 0.00–0.11`, 8 relay outputs `CIO 100.00–100.07`, AC power supply, built-in USB Type-B peripheral port)
- **Observed Live Firmware:** `01.1E` (`FINS 05 01`)
- **Host Interface:** USB (`USB\VID_0590&PID_005B`)

## Live USB Descriptors & Endpoints (Verified)

- **USB Version:** `0x0110` (USB 1.1, Self Powered)
- **Manufacturer / Product Strings:** `OMRON` / `OMRON-PLC`
- **Configuration / Interface:** `bConfigurationValue = 1`, `bInterfaceNumber = 0`, `bAlternateSetting = 0`, Vendor Specific (`0xFF / 0x00 / 0x00`)
- **Endpoints:**
  - `0x82` — Bulk **IN** (`wMaxPacketSize = 64`)
  - `0x01` — Bulk **OUT** (`wMaxPacketSize = 64`)
- **Bulk IN ZLP behavior:** The CP1E may return zero-length packets (`0` bytes) on Bulk IN before delivering the response frame. `OmronUsbTransport` drains stale packets on `open()` and skips empty IN packets within the exchange timeout until the full Toolbus frame arrives.

## Verified USB Framing (`OmronToolbusFraming`)

Live hardware probing confirmed the CP1E-E20SDR-A uses **Omron Toolbus 3-byte header + big-endian sum16 checksum** framing over the USB bulk pipes:

```text
[ 0xAB ] [ len_hi, len_lo ] [ FINS frame (N bytes) ] [ sum16_hi, sum16_lo ]
```

- `len` (16-bit big-endian) = `N + 2` (FINS payload length + 2 checksum bytes).
- `sum16` (16-bit big-endian) = arithmetic sum `& 0xFFFF` of all preceding bytes starting from `0xAB`.
- Example verified live `05 01` exchange:
  - **TX:** `ab 00 0e 80 00 02 00 00 00 00 00 00 02 05 01 01 43`
  - **RX:** `ab 00 ae c0 00 02 00 00 00 00 00 00 02 05 01 00 00 43 50 31 45 2d 45 32 30 53 44 52 2d 41 ... 08 5b` (`CP1E-E20SDR-A`, FW `01.1E`)

## Live Read-Only Verification Snapshot

- `openplc omron info`: `model="CP1E-E20SDR-A"`, `firmware_version="01.1E"`, `series="CP1E"`
- `openplc omron status`: `mode="run"`, `fatal_error=false`, `non_fatal_error=false`, `status_byte=0x01`
- `openplc omron read CIO 0 --count 1`: `0x0000`
- `openplc omron read CIO 100 --count 1`: `0x0000`
- `openplc omron read DM 0 --count 4`: `[36799, 8515, 39340, 42502]` (`0x8FBF`, `0x2143`, `0x99AC`, `0xA606`)
- `openplc omron ladder`:
  - Program: `NewProgram1` (`336` bytes / `84` 32-bit words, magic `0xA5A55A5A`)
  - Decoded ladder: `LD CIO 0.00` (`0x80811801`) → `OUT CIO 100.00` (`0xC0C118C9`) → `END(001)` (`0xC09220E0`)

## User Memory (UM) & FINS `03 06` Notes

- FINS `03 06` (`PROGRAM AREA READ`, `program_number = 0xFFFF`) returns big-endian chunks from UM and sets bit 15 (`0x8000`) on the returned size word along with end code `0x1104` on the final partial chunk when reading past UM end.
- Observed CP1E UM compiled 32-bit instruction layout:
  - `0xC0DE____` prologue (`0xC0DE26F0`), `0x8214____` / `0x8294____` section init, instructions, `0x8014DEAD` / `0x8094DEAD` code sentinels, and `0xC05E____` epilogue.
  - Byte-addressed CIO operands start at `0x1800` (`0x1801` = CIO 0 low byte, `0x18C9` = CIO 100 low byte) with bit index in bits `[26:24]`.

## Windows Driver Notes (Code 39 / HVCI & WinUSB)

- **Original State:** Windows 11 with **Memory Integrity (HVCI)** enabled blocked Omron's legacy `NSX_CUSB.sys` (`oem56.inf`, v`1.0.7.0`, dated `2015-05-14`) with **Code 39**.
- **Resolution (keeps HVCI ON):** Bound Microsoft's signed inbox **WinUSB** driver (`v6.1.7600.16385`) to `OMRON-PLC` (`0590:005B`) via **Zadig** (`Options -> List All Devices -> OMRON-PLC -> WinUSB -> Replace Driver`), yielding `Status=OK`, `Service=WinUSB`, `ConfigManagerErrorCode=0`.
- **Linux / macOS:** See [README.md](../README.md) for `udev` rule and `libusb` setup; no proprietary kernel driver is needed on Linux or macOS.

## CP1E-E20SDR-A Memory Map & FINS Area Codes

| Area | Aliases | Word Code | Bit Code | CP1E-E20 Range | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CIO` | `IO`, `IR` | `0xB0` | `0x30` | `0..6143` | Inputs `CIO 0.00–0.11`, Relay outputs `CIO 100.00–100.07` |
| `DM` | `D` | `0x82` | `0x02` | `0..2047` | Data Memory words |
| `WR` | `W` | `0xB1` | `0x31` | `0..99` | Work Area |
| `HR` | `H` | `0xB2` | `0x32` | `0..49` | Holding Relay Area |
| `AR` | `A` | `0xB3` | `0x33` | `0..753` | Auxiliary Area |
| `TIM` / `CNT` | `T`, `C` | `0x89` | `0x09` | `0..255` | Timer/Counter PV & flags |
