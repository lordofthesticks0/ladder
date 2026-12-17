# Easycon FX3UE Ethernet (TCP 5556) Protocol Reference

Everything documented here was observed and verified **live** against an **Easycon FX3UE** (`D8001 = 24319` / `0x5EFF`, firmware `3.19`) at `192.168.1.10` over Ethernet, including passive TCP proxy capture of **GX Works2** `Write to PLC` traffic and end-to-end live verification of `E10`, `E7`/`E8`, Remote `STOP`/`RUN`, and `E11` ladder upload + edit + restore.

---

## 1. Network & W5500 Socket Topology

The Easycon FX3UE uses an embedded **WIZnet W5500** (`D8413 = 4`) connected via SPI1:

| Property | Observed Value |
| :--- | :--- |
| IPv4 Address | `192.168.1.10` (`255.255.255.0`, GW `192.168.1.1`) |
| MAC Address | `E0:01:4C:01:98:20` |
| Open TCP Port | **`5556`** (MELSOFT Connection) |
| Closed / Silent Ports Probed | TCP `502`, `5559`; UDP `502`, `5551`, `5556`, `5559`, `5562` |
| Max Concurrent TCP `5556` Sockets | **6 concurrent connections** (`7th` receives `ECONNREFUSED`) |

From an `E01 0x8000` overread (`+0x60..+0xBF`), the W5500 socket table (`8 × 9`-byte entries starting at `+0x77`) shows:
- **Sockets `0..4` and `7`:** local port `5556` (`0x15B4`) — explaining the observed limit of 6 simultaneous connections (`5 + 1 = 6`).
- **Socket `5`:** local port `502` (`0x01F6`, inactive in current parameters).
- **Socket `6`:** local port `5559` (`0x15B7`) targeting destination port `123` (`0x007B`, SNTP).

Always close TCP sockets promptly (`with EasyconFX3UEDriver(...) as plc:`) to avoid exhausting the 6 hardware sockets.

---

## 2. Wire Framing & Quirks (`TCP 5556`)

### ENQ Handshake
- **TX:** `05` (`ENQ`)
- **RX:** `06` (`ACK`)

### Request vs. Response Framing (`0x82` vs. `0x02`)

```text
Request:   [0x82] [ASCII Command + Params] [0x03] [SUM8_HI] [SUM8_LO]
Response:  [0x02] [Uppercase ASCII Hex]    [0x03] [SUM8_HI] [SUM8_LO]
```

**Critical STX Quirk:**
- Requests **MUST** begin with **`0x82`** (equivalent to `STX | 0x80`, the 7-bit-even parity bit of `0x02`, even though the rest of the ASCII request bytes are standard 8-bit ASCII without parity bit!). Sending `0x02` as the request start byte results in a **silent drop / timeout**.
- Responses begin with **`0x02`** (`STX`), contain uppercase ASCII hex pairs, terminate with `0x03` (`ETX`), and end with a 2-character uppercase ASCII `sum8` checksum:

```python
checksum = f"{sum(frame_after_stx_through_etx_inclusive) & 0xFF:02X}"
```

### Error Behavior
- **Bad checksum or `0x02` request STX:** silent drop (`0` bytes / timeout).
- **Invalid / out-of-range `E01` address (e.g. `< 0x8000`):** single byte `0x15` (`NAK`).

---

## 3. Command Set

| Command | Format | Max Len | Verification Status | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `ENQ` | `05` | — | **Live-verified** | Returns `06` (`ACK`) |
| `E00` | `82 E00 <addr4> <len2> 03 <sum2>` | `255` B | **Live-verified** | FX3U extended device read (16-bit LE / bit-packed) |
| `E01` | `82 E01 <addr4> <len2> 03 <sum2>` | `255` B | **Live-verified** | Parameter (`0x8000..0x805B`) and ladder (`>= 0x805C`) read |
| `0` | `82 0 <addr4> <len2> 03 <sum2>` | `254` B | **Live-verified** | Legacy FX2N read (`0x0E00`=D8000, `0x1000`=D0, `0x0C00`=C32) |
| `E10` | `82 E10 <addr4> <len2> <hex...> 03 <sum2>` | `255` B | **Live-verified** | FX3U extended device write (`D7999` word & `M7679` byte/bit) |
| `E7` / `E8` | `82 E7 <lo2><hi2> 03 <sum2>` / `E8` | — | **Live-verified** | Extended Force ON / OFF with **byte-swapped 16-bit LE bit address** `(E00_byte - 0x8000)*8 + bit` |
| `F71` | `82 F71805C1FD5C0FF 03 80` | — | **Live-verified** | GX Works2 32k-step program area erase/fill (`0xFF`) |
| `E11` | `82 E11 <addr4> <len2> <hex...> 03 <sum2>` | `254` B | **Live-verified** | Program (`0x805C+`) and parameter (`0x8000..0x805B`) flash write |
| `E67` | `82 E67 03 B5` | — | **Live-verified** | GX Works2 parameter flash commit |
| `B` | `82 B 03 45` | — | **Live-verified** | Program flash commit & checksum recalculation (required to avoid `D8064 = 6401`) |
| `EEA` | `82 EEA2001FFFF 03 A9` | — | **Live-verified** | GX Works2 end-of-online-write session |

### Critical `E01 0x805C` Boundary Quirk

On the Easycon FX3UE, `E01 0x8000` reads from the 92-byte parameter buffer (`0x8000..0x805B`). Reading more than `92` (`0x5C`) bytes starting at `0x8000` **overreads into the adjacent W5500 Ethernet config struct** (`+0x60..+0xBF`) instead of returning ladder instructions. Compiled ladder bytecode begins strictly at **`E01 0x805C`**.

`EasyconFX3UEDriver` enforces this separation:
- `read_parameters_raw()` reads `(0x8000, 0x5C)`.
- `read_program_raw()` starts strictly at `0x805C`.

---

## 4. Verified `E00` Memory Map

Implemented in [src/openplc/drivers/easycon/memory_map.py](../src/openplc/drivers/easycon/memory_map.py):

| Area | PLC Range | Type | `E00` Base & Formula | Verification |
| :--- | :--- | :--- | :--- | :--- |
| `D` | `0..7999` | 16-bit LE word | `0x4000 + n * 2` (`0x4000..0x7E7F`) | **Live-verified** (`D800=2731`, `D840=6.0126`, `D1100`, `D2000..2200`) |
| `SD` | `8000..8511` | 16-bit LE word | `0x8000 + (n - 8000) * 2` (`0x8000..0x83FF`) | **Live-verified** (`D8000=200`, `D8001=24319`, RTC, IP, MAC) |
| `T` | `0..255` | 16-bit LE word | `0x0800 + n * 2` (`0x0800..0x09FF`) | Standard FX3U mapping |
| `C` | `0..199` | 16-bit LE word | `0x0A00 + n * 2` (`0x0A00..0x0B8F`) | Standard FX3U mapping |
| `C32` | `200..255` | 32-bit LE dword | `0x0C00 + (n - 200) * 4` (`0x0C00..0x0CDF`) | **Live-verified** (`C235` at `0x0C8C` tracks live flow pulses) |
| `M` | `0..7679` | Bit (8/byte) | `0x8800 + (n // 8)`, bit `n % 8` (`0x8800..0x8BBF`) | **Live-verified** (`M10, M20, M30, M40` ON) |
| `SM` | `8000..8511` | Bit (8/byte) | `0x8C00 + ((n - 8000) // 8)`, bit `(n - 8000) % 8` | **Live-verified** (`M8000=RUN`, `M8013`, `M8018`, `M8063`) |
| `Y` | `000..377` (octal) | Bit (8/byte) | `0x8BC0 + (idx // 8)`, bit `idx % 8` | **Live-verified** (`Y001=ON` grow light) |
| `X` | `000..377` (octal) | Bit (8/byte), R/O | `0x8CA0 + (idx // 8)`, bit `idx % 8` | **Live-verified** (`X000/X001` flow/inputs toggling live) |
| `S` | `0..4095` | Bit (8/byte) | `0x8CE0 + (n // 8)`, bit `n % 8` | Standard FX3U mapping |
| `CC` | `0..255` | Bit (8/byte) | `0x92E0 + (n // 8)`, bit `n % 8` | **Live-verified** (`C235` coil at `0x92FD` bit 3 = `0x08`) |

---

## 5. Verified Live Wire Traces

### Read `D8000..D8001` (`E00 0x8000`, 4 bytes)
- **TX:** `82 45 30 30 38 30 30 30 30 34 03 44 34` (`\x82E00800004\x03D4`)
- **RX:** `02 43 38 30 30 46 46 35 45 03 45 34` (`\x02C800FF5E\x03E4`)
- Decoded LE 16-bit words: `0x00C8` (`200`), `0x5EFF` (`24319`).

### Read First 16 Bytes of Compiled Ladder (`E01 0x805C`, 16 bytes)
- **TX:** `82 45 30 31 38 30 35 43 31 30 03 45 41` (`\x82E01805C10\x03EA`)
- **RX Payload:** `04 34 fa ff 64 58 0a c8 fc ff 6f 58 14 c8 28 c8`
- Decoded instructions: `LDI X004`, `MPS`, `ANI M100`, `OUT M10`, `MPP`, `ANI M111`, `OUT M20`, `OUT M40`.

### Live-Verified GX Works2 Program Upload Sequence (`E11`)
Captured live via `tools/easycon_tcp_proxy.py` (`127.0.0.1:5556` → `192.168.1.10:5556`) during GX Works2 **Write to PLC**, then reproduced and verified end-to-end (including live execution of an added rung `LD M1534; OUT M1535` and bit-for-bit restore of the original 1,238-step Smart Farming ladder):

1. **Remote STOP:** `E7 2560` (`M8037` ON, `0x6025` swapped) → `0x06` (`ACK`).
2. **Enter Program Write Mode:** `E7 7660` (`M8118` ON, `0x6076` swapped, exact frame `82 45 37 37 36 36 30 03 35 32`) → `0x06`.
3. **Erase Program Area:** `F71805C1FD5C0FF` (exact frame `82 46 37 31 38 30 35 43 31 46 44 35 43 30 46 46 03 38 30`) → `0x06`.
4. **Write Ladder Chunks (`E11`):** Write `0xFE` (`254`)-byte chunks starting at `0x805C`, padding the final chunk after `0x000F` (`END`) with `0xFF` → `0x06` per chunk.
5. **Exit Program Write Mode:** `E8 7660` (`M8118` OFF, exact frame `82 45 38 37 36 36 30 03 35 33`) → `0x06`.
6. **Commit & Checksum Recalc:** `B` (`82 42 03 34 35`) → `0x06`, followed by `EEA2001FFFF` (`82 45 45 41 32 30 30 31 46 46 46 46 03 41 39`) → `0x06`.
   - *Quirk:* Writing `E11` without `M8118` + `B` leaves the last STM32 2 KB flash page unflushed and triggers `M8064=ON, D8064=6401` (Program checksum error). Sending `B` + `EEA2001FFFF` commits Flash and clears `6401`.
7. **Remote RUN:** `E8 2560` (`M8037` OFF) + `E7 2360` (`M8035` ON) + `E7 2460` (`M8036` ON) → `M8000=ON`, `errors=[]`.

---

## 6. Verified vs. Open Questions

| Aspect | Status | Notes |
| :--- | :--- | :--- |
| ENQ (`0x05 -> 0x06`) & `0x82` request / `0x02` response STX | **Live-verified** | `0x02` requests silently dropped; 6-socket W5500 limit measured |
| `E00` reads across `D`, `SD`, `M`, `SM`, `X`, `Y`, `C32`, `CC` | **Live-verified** | Confirmed against live RTC, flow pulses (`C235`), and outputs |
| `E01` parameter (`0x8000..0x805B`) vs. ladder (`0x805C+`) split | **Live-verified** | Full 2,476-byte program read with `unknown_count = 0` |
| `E10` memory write & `E7`/`E8` bit force | **Live-verified** | Verified on `D7999` (`0x1234`) and `M7679` (`E7 FF5D` / `E8 FF5D`) |
| Remote `STOP`/`RUN` & `E11` ladder upload/edit/restore | **Live-verified** | Verified `LD M1534 -> OUT M1535` live scan execution + exact SHA-256 restore |
| Timer/Counter `T0..T255` & `C0..C199` non-zero `E00` values | **Partially open** | Addresses match standard FX3U; all live `T` & `C<200` were `0` at capture |
