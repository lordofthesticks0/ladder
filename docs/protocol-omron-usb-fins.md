# Omron SYSMAC USB & FINS Protocol Reference

Everything documented here was observed and verified against a live **Omron CP1E-E20SDR-A** (firmware `01.1E`) over USB.

## 1. USB Descriptors & Endpoints (`0x0590:0x005B`)

Enumerated from the live PLC via `pyusb` / `libusb`:

| Descriptor Field | Observed Value |
| :--- | :--- |
| `idVendor` | `0x0590` (`OMRON`) |
| `idProduct` | `0x005B` (`OMRON-PLC`) |
| `bcdUSB` | `0x0110` (USB 1.1) |
| `bcdDevice` | `0x0100` (1.00) |
| `bDeviceClass / SubClass / Protocol` | `0x00 / 0x00 / 0x00` (specified at interface) |
| `bMaxPacketSize0` | `64` bytes |
| `iManufacturer` | `"OMRON"` |
| `iProduct` | `"OMRON-PLC"` |
| `iSerialNumber` | `0` (not populated) |
| `bConfigurationValue` | `1` (Self-Powered, `bMaxPower = 2 mA`) |
| `bInterfaceNumber / AlternateSetting` | `0 / 0` (`bInterfaceClass = 0xFF` Vendor Specific, `0x00 / 0x00`) |
| **Bulk IN Endpoint** | `0x82` (`wMaxPacketSize = 64` bytes) |
| **Bulk OUT Endpoint** | `0x01` (`wMaxPacketSize = 64` bytes) |

### Observed Bulk IN ZLP & FIFO Behavior

When communicating over Bulk IN (`0x82`) via WinUSB:

1. **Zero-Length Packets (ZLPs):** The PLC frequently emits `0`-byte packets on `0x82` before delivering the actual response bytes. A single `ep_in.read()` call can return `b""` and leave the real reply queued in the IN pipe.
2. **Stale Queue Desync:** If a caller aborts after a `0`-byte read and sends the next command, subsequent reads return replies shifted by one or more commands.
3. **Transport Mitigation (`OmronUsbTransport`):**
   - `open()` calls `drain_in()` to flush any stale IN packets (ignoring ZLPs until a genuine `USBTimeoutError`).
   - `exchange()` loops past empty `0`-byte reads within the timeout deadline and, for `0xAB` frames, continues reading until `len(buf) >= 3 + declared_len` (handling multi-packet replies > 64 bytes, such as the 177-byte `05 01` response and 270+ byte `03 06` responses).

---

## 2. Verified USB Framing (`OmronToolbusFraming`)

Live read-only probing (`openplc omron probe`) established that the CP1E-E20SDR-A ignores 4-byte `AB 00 <len16>` headers, checksumless `AB <len8>` frames, raw FINS, and ASCII Host Link on USB bulk pipes. It responds immediately to **Omron Toolbus 3-byte header + sum16** framing:

```text
+------+-----------+-----------+---------------------+--------------+--------------+
| 0xAB | len_hi    | len_lo    | FINS Payload (N B)  | sum16_hi     | sum16_lo     |
+------+-----------+-----------+---------------------+--------------+--------------+
  1 B    1 B         1 B         N bytes               1 B            1 B
```

- **Magic byte:** `0xAB`
- **Length (`len16_be`):** 16-bit big-endian unsigned integer equal to **`N + 2`** (FINS payload length plus the 2 trailing checksum bytes).
- **Checksum (`sum16_be_all`):** 16-bit big-endian arithmetic sum (`sum(frame_bytes) & 0xFFFF`) computed over all bytes from `0xAB` through the end of the FINS payload (excluding the 2 checksum bytes themselves).

---

## 3. FINS Header & Implemented Commands

### 10-Byte Binary FINS Header (`FinsHeader`)

| Byte | Field | Command Default | Meaning |
| :--- | :--- | :--- | :--- |
| `0` | `ICF` | `0x80` | Information Control Field (`0x80` = command, reply required; `0xC0` = response) |
| `1` | `RSV` | `0x00` | Reserved (`0x00`) |
| `2` | `GCT` | `0x02` | Gateway Count |
| `3` | `DNA` | `0x00` | Destination Network Address (`0x00` = local) |
| `4` | `DA1` | `0x00` | Destination Node Address (`0x00` = local CPU) |
| `5` | `DA2` | `0x00` | Destination Unit Address (`0x00` = CPU unit) |
| `6` | `SNA` | `0x00` | Source Network Address |
| `7` | `SA1` | `0x00` | Source Node Address |
| `8` | `SA2` | `0x00` | Source Unit Address |
| `9` | `SID` | `0x01..0xFF` | Service ID (incremented per request and echoed in response) |

### Command Set Implemented (`src/openplc/drivers/omron/fins.py`)

| MRC | SRC | Command | Payload Summary |
| :--- | :--- | :--- | :--- |
| `05` | `01` | Controller Data Read | Optional detail byte (`None` by default; 2-byte command verified live). Returns 20-byte ASCII model + 20-byte ASCII version + hardware metadata. |
| `06` | `01` | Controller Status Read | No extra params. Returns status byte + mode byte (`0x00=PROGRAM`, `0x02=MONITOR`, `0x04=RUN`) + fatal/non-fatal error flags. |
| `01` | `01` | Memory Area Read | `area_code(1B) + addr(2B BE) + bit(1B) + count(2B BE)`. Reads words or bits from `CIO`, `DM`, `WR`, `HR`, `AR`, `TIM`, `CNT`. |
| `01` | `02` | Memory Area Write | `area_code(1B) + addr(2B BE) + bit(1B) + count(2B BE) + data`. Writes words (2B BE each) or bits (`0x01`/`0x00`). |
| `03` | `06` | Program Area Read | `prog_no(2B BE, 0xFFFF) + offset(4B BE) + num_bytes(2B BE)`. Reads User Memory (UM) chunks; see [omron-cp1e-um-format.md](omron-cp1e-um-format.md). |
| `03` | `07` | Program Area Write | `prog_no(2B BE, 0xFFFF) + offset(4B BE) + size_word(2B BE, bit 15 = last) + data`. Requires `PROGRAM` mode (`04 02`). |
| `04` | `01` | Run | `prog_no(2B BE, 0xFFFF) + mode(1B: 0x02=MONITOR, 0x04=RUN)`. May return `0x2605`/`0x2685` ("Service already executing") briefly right after `03 07`; `OmronCP1EDriver.run()` retries automatically. |
| `04` | `02` | Stop | No extra params. Switches PLC to `PROGRAM` mode. |
| `23` | `01` | Forced Set/Reset | `count(2B BE = 1) + spec(2B BE: 0x0001=ON, 0x0000=OFF, 0x8000=Cancel) + area(1B) + word(2B BE) + bit(1B)`. |
| `23` | `02` | Forced Set/Reset Cancel | Cancels all forced bits on the PLC. |

---

## 4. Verified Live Wire Traces

### Controller Data Read (`05 01`)

- **TX (17 bytes):**
  ```text
  ab 00 0e 80 00 02 00 00 00 00 00 00 02 05 01 01 43
  ```
  - `ab` = magic, `00 0e` = length 14 (`12` FINS bytes + `2` csum), `01 43` = sum16.
- **RX (177 bytes):**
  ```text
  ab 00 ae c0 00 02 00 00 00 00 00 00 02 05 01 00 00
  43 50 31 45 2d 45 32 30 53 44 52 2d 41 20 20 20 20 20 20 20   ("CP1E-E20SDR-A       ")
  30 31 2e 31 45 00 00 00 00 00 ...                             ("01.1E")
  ... 08 5b
  ```
  - `00 ae` = length 174 (`172` FINS bytes + `2` csum), `08 5b` = sum16.

### Memory Area Read (`01 01`, `D0..D3`)

- **RX FINS payload (`c0 00 02 00 00 00 00 00 00 02 01 01 00 00 8f bf 21 43 99 ac a6 06`):**
  - End code `00 00` (Normal completion)
  - 4 big-endian 16-bit words: `0x8FBF` (`36799`), `0x2143` (`8515`), `0x99AC` (`39340`), `0xA606` (`42502`).
