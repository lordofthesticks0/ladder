# Omron CP1E User Memory (UM) & Ladder Bytecode Format

This document captures everything observed by reading the live User Memory (UM) of the **Omron CP1E-E20SDR-A** (`FW 01.1E`) via FINS `03 06` (`PROGRAM AREA READ`), implemented in [fins.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/fins.py) and [um.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/um.py).

## 1. Reading User Memory via FINS `03 06`

### Request Format

```text
[10B FINS Header] [03 06] [program_number (2B BE)] [offset (4B BE)] [num_bytes (2B BE)]
```

- `program_number`: `0xFFFF` (CPU user program area).
- `offset`: Byte offset into UM (`0`, `256`, `512`, ...).
- `num_bytes`: Chunk size requested (e.g., `256` = `0x0100`).

### Response Format & CP1E End-of-UM Behavior

```text
[10B FINS Header] [03 06] [end_code (2B)] [prog_no (2B)] [beg_offset (4B)] [size_word (2B)] [UM bytes...]
```

**Observed CP1E hardware quirk:** When a `03 06` request reads past the end of User Memory (e.g., requesting `256` bytes starting at `offset = 256` when total UM size is `336` bytes):

- The CP1E returns FINS end code **`0x1104`** ("Address range exceeded"), **not** `0x0000`.
- Simultaneously, `size_word` has **bit 15 (`0x8000`) set** (`0x8050` = `is_last=True`, `nbytes=0x0050 = 80`) and **delivers the valid final 80 bytes** (`256 + 80 = 336` bytes total).
- `parse_program_area_read()` in `fins.py` accepts `0x0000` and `0x1104` when `is_last=True` and `len(raw) >= 22 + nbytes`.

---

## 2. UM Container Structure (336 Bytes / 84 × 32-Bit Words)

Every field in the live CP1E UM dump is aligned to **32-bit big-endian words** (`w00..w83`):

| Word Range | Byte Offset | Observed Hex | Meaning |
| :--- | :--- | :--- | :--- |
| `w00` | `0x0000` | `0x0000BBDB` | UM checksum A |
| `w01` | `0x0004` | `0x00006674` | UM checksum B |
| `w02` | `0x0008` | `0xA5A55A5A` | UM container magic marker |
| `w06` | `0x0018` | `0x10000000` | Header flag / config word |
| `w09..w16` | `0x0024..0x0040` | `0x00202020` (×8) | Space-padded header field (`"   "`) |
| `w17` | `0x0044` | `0x00000054` | Total UM length in 32-bit words (`0x54 = 84` words = `336` bytes) |
| `w18` | `0x0048` | `0x0000001A` | Header offset/count (`0x1A = 26`) |
| `w26..w41` | `0x0068..0x00A4` | `0x00800000` (×16) | Task / slot table entries (16 slots) |
| `w42` | `0x00A8` | `0x03400021` | Task descriptor word |
| `w59` | `0x00EC` | `0x00000100` | Program entry descriptor |
| `w60` | `0x00F0` | `0x00000019` | Program metadata length / descriptor |
| `w61..w64` | `0x00F4..0x0100` | `00 4e 65 77`, `00 50 72 6f`, `00 67 72 61`, `00 6d 31 00` | Packed 3-ASCII-bytes-per-word program name: **`"NewProgram1"`** |
| `w74..w83` | `0x0128..0x014C` | *(see Section 3)* | Compiled task/ladder instruction block |

---

## 3. Compiled Code Block (`w74..w83`)

Observed compiled words for the live single-rung program (`NewProgram1`):

| Word | Byte Offset | Raw 32-Bit Hex | Kind | Decoded Mnemonic / Role |
| :--- | :--- | :--- | :--- | :--- |
| `w74` | `0x0128` | `0xC0DE26F0` | `PROLOGUE` | `TASK_PROLOGUE` (starts with `0xC0DE`) |
| `w75` | `0x012C` | `0x82140100` | `SECTION_INIT` | Task/section init |
| `w76` | `0x0130` | `0x82940000` | `SECTION_INIT` | Task/section init |
| `w77` | `0x0134` | `0x80811801` | `INSTRUCTION` | `LD CIO 0.00` |
| `w78` | `0x0138` | `0xC0C118C9` | `INSTRUCTION` | `OUT CIO 100.00` |
| `w79` | `0x013C` | `0xC09220E0` | `INSTRUCTION` | `END(001)` |
| `w80` | `0x0140` | `0x8014DEAD` | `SENTINEL` | `CODE_SENTINEL` (`0xDEAD` end-of-code marker) |
| `w81` | `0x0144` | `0x8094DEAD` | `SENTINEL` | `CODE_SENTINEL` (`0xDEAD` end-of-code marker) |
| `w82` | `0x0148` | `0xC05E0004` | `EPILOGUE` | Program trailer (`0xC05E`) |
| `w83` | `0x014C` | `0xC05E06F4` | `EPILOGUE` | Program trailer (`0xC05E`) |

### CIO Bit Operand Encoding (`0x1800` Byte Base)

For `LD` (`(op_hi & 0xF8FF) == 0x8081`) and `OUT` (`(op_hi & 0xF8FF) == 0xC0C1`) instructions with low 16-bit operand `addr` in `[0x1800, 0x4800)`:

- `byte_offset = addr - 0x1800`
- `channel = byte_offset // 2`
- `is_low_byte = (byte_offset % 2) == 1` (in big-endian 16-bit channel storage, odd byte holds bits `00..07`; even byte holds bits `08..15`)
- `bit_in_byte = (word >> 24) & 0x07`
- `bit = bit_in_byte` if `is_low_byte` else `8 + bit_in_byte`

**Verification against live hardware:**
- `0x80811801`: `addr = 0x1801` → `byte_offset = 1` → `channel = 0`, `low_byte`, `bit = 0` → **`CIO 0.00`**
- `0xC0C118C9`: `addr = 0x18C9` → `byte_offset = 201` → `channel = 100`, `low_byte`, `bit = 0` → **`CIO 100.00`**

---

## 4. Verified vs. Open Research Questions

| Aspect | Status | Notes |
| :--- | :--- | :--- |
| FINS `03 06` chunking + `0x1104`/`0x8000` last-chunk handling | **Live-verified** | Works cleanly across full 336-byte UM read |
| UM magic (`0xA5A55A5A`), word count (`w17`), packed program name (`w61..w64`) | **Live-verified** | Parsed `"NewProgram1"`, 84 words |
| `LD CIO 0.00`, `OUT CIO 100.00`, `END(001)`, `0xC0DE`/`0xDEAD`/`0xC05E` | **Live-verified** | Matches the single-rung program running on the PLC |
| Non-zero bit offsets (`01..15`), `LD NOT`, `AND`, `OR`, `WR`/`HR`/`DM`/`TIM` opcodes | **Open** | Unrecognized words are preserved safely as `UNKNOWN` with raw hex |
| UM checksum algorithm (`w00`, `w01`) & FINS `03 07` write | **Open** | Needed before implementing safe ladder write/download |
