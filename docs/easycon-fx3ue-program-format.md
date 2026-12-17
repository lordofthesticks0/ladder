# Easycon FX3UE Program & Bytecode Format (`E01 0x8000` / `0x805C`)

This document describes the FX3U parameter block and compiled ladder bytecode read live from `192.168.1.10` via `E01` and implemented in [src/openplc/drivers/easycon/program.py](../src/openplc/drivers/easycon/program.py).

---

## 1. Memory Layout

| `E01` Address Range | Length | Contents |
| :--- | :--- | :--- |
| `< 0x8000` | — | Returns `0x15` (`NAK`) |
| `0x8000..0x805B` | `92` B (`0x5C`) | FX3U Parameter Block (`capacity_code = 0x0010` at `+0x00`, 40-byte space-padded title at `+0x08..+0x2F`, latch/device config words at `+0x30..+0x43`) |
| `0x8000 + 0x60..0xBF` (overread only) | `96` B | Adjacent W5500 IP/mask/gateway + 8 socket config records |
| `0x805C..END` | variable | Compiled 16-bit LE FX3U ladder instructions ending with `0x000F` (`END`), followed by `0xFFFF` erased flash padding |

---

## 2. Compiled Instruction Encoding (16-Bit Little-Endian Words)

### Single-Word Control & Stack Instructions
- `0x0000`: `NOP`
- `0x000F`: `END`
- `0xFFF8`: `ANB`, `0xFFF9`: `ORB`, `0xFFFA`: `MPS`, `0xFFFB`: `MRD`, `0xFFFC`: `MPP`, `0xFFFD`: `INV`

### Single-Word Basic Bit Instructions (`0x2000..0x7FFF`, `0xC000..0xEFFF`)
Top nibble encodes opcode (`2=LD`, `3=LDI`, `4=AND`, `5=ANI`, `6=OR`, `7=ORI`, `C=OUT`, `D=SET`, `E=RST`), and low 12 bits encode the bit device:
- `0x000..0x3FF`: `S0..S1023`
- `0x400..0x4FF`: `X000..X377` (octal)
- `0x500..0x5FF`: `Y000..Y377` (octal)
- `0x600..0x6FF`: `T0..T255`
- `0x800..0xDFF`: `M0..M1535`
- `0xE00..0xEFF`: `C0..C255`
- `0xF00..0xFFF`: `M8000..M8255`

### Two-Word Extended Bit Instructions
Opcodes `0x0002=OUT`, `0x0003=SET`, `0x0004=RST`, `0x000C=RST`, `0x01C2=LD`, `0x01C3=LDI`, `0x01C4=AND`, `0x01C5=ANI`, `0x01C6=OR`, `0x01C7=ORI`, `0x01CA=LDP`, `0x01CB=LDF`, `0x01CC=ANDP`, `0x01CD=ANDF`, `0x01CE=ORP`, `0x01CF=ORF` followed by a 16-bit device word:
- `0x8000..0x8FFF`: 12-bit device `w - 0x8000` (e.g. `0x8F0B = M8011`, `0x8F0D = M8013`, `0x8EEB = C235`)
- `0x9000..0x90FF`: `M(8256 + (w - 0x9000))` (e.g. `0x909A = M8410`, `0x90AE = M8430`)
- `0x9C00..0xA7FF`: `S(1000 + (w - 0x9C00))`
- `0xA800..0xBFFF`: `M(1536 + (w - 0xA800))` (e.g. `0xA9D0 = M2000`)

### Timer & Counter Outputs
- `0x0600..0x06FF` + 2-word 16-bit operand → `OUT T<n> <op>`
- `0x0E00..0x0EC7` + 2-word 16-bit operand → `OUT C<0..199> <op>`
- `0x0EC8..0x0EFF` + 4-word 32-bit operand → `OUT C<200..255> <op32>` (e.g. `OUT C235 K999999`)

### Applied Instructions (`0x0010..0x03FF`, Pulse `| 0x1000`)
- `is_32bit = bool(op & 1)`, `is_pulse = bool(op & 0x1000)`, `fnc = ((op & 0xEFFF) - 0x0010) // 2`.
- 16-bit operands use 2 words `(w0, w1)` with `h = w >> 8`, `l = w & 0xFF`, `v = (l1 << 8) | l0`:
  - `(0x80, 0x80)`: signed `K` constant
  - `(0x82, 0x80)`: `H` hex constant
  - `(0x84, 0x80)`: 12-bit bit device (`M800`, `M900`, ...)
  - `(0x86, 0x86)`: `D0..D999` (`D{v // 2}`)
  - `(0x86, 0x88)`: `D1000..D7999` (`D{1000 + v // 2}`)
  - `(0x86, 0x80)`: `D8000..D8511` (`D{8000 + v // 2}`)
  - `(0x86, 0x84)`: `C0..C199` (`C{v // 2}`) or `C200..C255` (`C{200 + (v - 0x0200) // 4}`)
- 32-bit operands use 4 words `(w0, w1, w2, w3)`:
  - `(h0, h1, h2, h3) == (0x80, 0x90, 0x80, 0x80)`: IEEE-754 LE float `E` from `(l0, l1, l2, l3)`
  - `(h0, h1, h2, h3) == (0x80, 0x80, 0x80, 0x80)`: signed 32-bit `K` from `(l0, l1, l2, l3)`
  - `(h2, h3) == (0x80, 0x80)`: register/device operand decoded via the 16-bit pair `(w0, w1)`

---

## 3. Live Smart Farming Program Summary (Cross-Checked with `.gxw`)

Reading `E01 0x805C` from `192.168.1.10` yields **`2,476` bytes (`1,238` steps, `287` instructions, `0` unknown tokens)**, matching the subsystems in `Smart_Farming_(Final_Ladder).gxw`:

- **Steps `0..7` (Emergency & Enables):** `X004` NC switch controls `M10` (hydroponics), `M20` & `M40` (soil).
- **Steps `8..167` (Hydroponics pH):** `RD3A K0 D0 D800` → float `D840`, cyclic dosing timers `T20/T21` (`Y002` pH Up) and `T30/T31` (`Y003` pH Down) at thresholds `5.5` and `6.5`.
- **Steps `168..268` (Hydroponics TDS via RS485-2 Modbus):** `D8420 = H3081`, `ADPRW K1 H0003 H0000 K4 D950`, `D960 = D950 - 125`, `T10/T11` (`Y000` AB Mix `< 1100`, `Y004` water `> 1500`).
- **Steps `269..425` (Hydroponics Water Temp, Flow Counter, Circulation & Float):** `RD3A K2 D0 D1000` (`D1040` float); `C235` high-speed counter (`X000`) → `D1100`, divided by `7.5` (`D1110` → `D1115`); `WR3A K0 D0 D1140` (`M18`); `X002` float switch → `Y004`.
- **Steps `426..559` (Soil NPK via RS485-1 Modbus):** `D8400 = H3071`, `ADPRW K1 H0003 H0004..H0006` (`D200/D202/D204`) and `H0003` (`D250 / 10 -> D340`).
- **Steps `560..1206` (Soil pH, Soil Temp & 3-Pot Moisture):** `RD3A K3..K7 D0 D300/D400/D500/D600/D700`, hysteresis `350..700` driving `Y005` (Pot 1), `Y006` (Pot 2), `Y007` (Pot 3), and `Y010` (Soil Pump).
- **Steps `1207..1237` (Grow Light RTC):** Copies `D8013..D8015` to `D2000..D2200`; `6 <= D2200 <= 21` drives `Y001` (Grow Light), ending with `END` (`0x000F`).

> **Live Upload & Restore Verification:** Verified end-to-end against `192.168.1.10` using the GX Works2 `M8118` (`E7 7660`) → `F71` erase → `E11` (254 B chunks) → `E8 7660` → `B` commit → `EEA2001FFFF` sequence: appended `LD M1534; OUT M1535` (`0x2DFE 0xCDFF`), confirmed live scan execution (`M1534=1 -> M1535=1`) with zero faults, and restored the exact original 2,476-byte program (`SHA-256: 3817bc03...`). Note that standalone `0x0000` (`NOP`) before `END` triggers `M8065` (syntax error) on Easycon FX3UE.
