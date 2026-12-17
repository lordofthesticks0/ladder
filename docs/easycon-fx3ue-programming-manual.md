# Easycon FX3UE Programming & Logic Reference (Manual V2.8)

Structured engineering reference distilled from the official **Easycon FX3UE Series PLC Manual (Edition V2.8)** for writing, reviewing, and safely editing ladder programs on this PLC via `openplc` or GX Works2.

---

## 1. Hardware & Capacity Limits

| Parameter | Specification |
| :--- | :--- |
| Program Capacity | `32,000` steps (ARM Cortex-M4 + FLASH power-loss retention > 10 years) |
| Digital I/O | Logic range `X0..X377` / `Y0..Y377` (octal, 256 pts); hardware base `X0..X77` / `Y0..Y77` (64 pts) |
| High-Speed Pulse Outputs | 8 channels: `Y0..Y5` up to `200 kHz`, `Y6..Y7` up to `100 kHz` (`PLSY`, `PLSR`, `PLSV`, `ZRN`, `DSZR`, `DRVI`, `DRVA`) |
| Analog I/O | Up to 10× 12-bit AD inputs (`0–10V` / `4–20mA` / `NTC`); 2× 12-bit DA outputs (`0–10V`) |
| Communication | 1× `RS422`, 2× `RS485` (FX / Modbus RTU Master & Slave / `RS` / `RS2`), `CAN` I/O expansion (up to 16 slaves), `ENET` (W5500, 8 hardware sockets) |
| Indexing & Bit-of-Word | Supports `Dn.b` bit addressing and index formats `KnZn`, `HnZn`, `KnX/Y/M/T/C Zn`, `D/T/C nZn` |

---

## 2. Device / Element Ranges & Latch Boundaries

> [!WARNING]
> **`R` extended file registers are NOT supported** on Easycon FX3UE. Using `R` or out-of-range devices triggers fault `6505` / `6706`.

| Device | Range | Count | Retention / Notes |
| :--- | :--- | :--- | :--- |
| `X` (Input) | `X0..X377` (octal) | 256 | Hardware `X0..X77`; `X0..X5` support high-speed/interrupt (`X6/X7` do not) |
| `Y` (Output) | `Y0..Y377` (octal) | 256 | Hardware `Y0..Y77`; `Y0..Y7` pulse outputs |
| `M` (General) | `M0..M499` | 500 | Non-latching [variable] |
| `M` (Latch) | `M500..M1023` / `M1024..M7679` | 524 / 6656 | Power-loss holding ([variable] / [fixed]) |
| `M` (Special) | `M8000..M8511` | 512 | System status, clocks, comm, high-speed control |
| `S` (State) | `S0..S9` / `S10..S499` / `S500..S899` / `S900..S999` / `S1000..S4095` | 4096 | Init / General / Latch / Alarm / Fixed Latch (`STL` max 8 branches, max `S899` for `STL`) |
| `T` (Timer) | `T0..T199` (100ms), `T200..T245` (10ms), `T246..T249` (1ms ret.), `T250..T255` (100ms ret.), `T256..T511` (1ms) | 512 | 16-bit timers |
| `C` (16-bit) | `C0..C99` (general), `C100..C199` (latch) | 200 | Up counters |
| `C` (32-bit) | `C200..C219` (bi-dir gen.), `C220..C234` (bi-dir latch), `C235..C255` (HSC latch) | 56 | 32-bit counters |
| `D` (Data) | `D0..D199` (gen.), `D200..D511` (latch var.), `D512..D7999` (latch fixed), `D8000..D8511` (special) | 8512 | 16-bit words (pair for 32-bit / IEEE-754 float `E`) |
| `V` / `Z` | `V0..V7`, `Z0..Z7` | 16 | 16-bit index registers |
| `N` / `P` / `I` | `N0..N7` (MC), `P0..P4095` (CJ/CALL — **never use `P63`**), `I0..I5` (input), `I6..I8` (timer), `I010..I060` (counter) | — | `P63` causes syntax error `6507` |
| Constants | `K` (`-32768..32767` / 32-bit), `H` (`0..FFFF` / 32-bit), `E` (IEEE-754 float) | — | — |

---

## 3. Supported vs. Unsupported Instructions

- **32-bit (`D` prefix)** and **Pulse (`P` suffix)** variants are supported.
- Using any **unsupported** instruction triggers **fatal syntax error `6506` (`M8065=ON`, CPU stops)**.

### Basic Instructions (All Supported)
`LD`, `LDI`, `LDP`, `LDF`, `AND`, `ANI`, `ANDP`, `ANDF`, `ANB`, `OR`, `ORI`, `ORP`, `ORF`, `ORB`, `MPS` (max 12 nested), `MRD`, `MPP`, `MC` (`N0..N7`), `MCR`, `INV`, `PLS`, `PLF`, `OUT`, `SET`, `RST`, `NOP`, `MEP`, `MEF`, `END`, `STL` (up to 8 branches, continuous <= 9), `RET`.

### Supported Applied Instructions (by Category)
- **Program Flow:** `CJ`(00), `CALL`(01), `SRET`(02), `IRET`(03), `EI`(04), `DI`(05), `FEND`(06), `WDT`(07), `FOR`(08), `NEXT`(09)
- **Move & Compare:** `CMP`(10), `ZCP`(11), `MOV`(12), `SMOV`(13), `CML`(14), `BMOV`(15), `FMOV`(16), `XCH`(17), `BCD`(18), `BIN`(19)
- **Arithmetic & Word Logic:** `ADD`(20), `SUB`(21), `MUL`(22), `DIV`(23), `INC`(24), `DEC`(25), `WAND`(26), `WOR`(27), `WXOR`(28), `NEG`(29)
- **Rotate & Shift:** `ROR`(30), `ROL`(31), `RCR`(32), `RCL`(33), `SFTR`(34), `SFTL`(35), `WSFR`(36), `WSFL`(37), `SFWR`(38), `SFRD`(39), `SFR`(213), `SFL`(214)
- **Data Processing:** `ZRST`(40), `DECO`(41), `ENCO`(42), `SUM`(43), `BON`(44), `MEAN`(45), `ANS`(46), `ANR`(47), `SQR`(48), `FLT`(49), `REF`(50), `ZPUSH`(102), `ZPOP`(103), `WSUM`(140), `WTOB`(141), `BTOW`(142), `UNI`(143), `DIS`(144), `SWAP`(147), `SORT`(69), `SORT2`(149), `FDEL`(210), `FINS`(211), `POP`(212), `LIMIT`(256), `BAND`(257), `ZONE`(258), `SCL`(259), `SCL2`(269), `DABIN`(260), `BINDA`(261)
- **Data Block:** `BK+`(192), `BK-`(193), `BKCMP=`(194), `BKCMP>`(195), `BKCMP<`(196), `BKCMP<>`(197), `BKCMP<=`(198), `BKCMP>=`(199)
- **High-Speed & Positioning:** `HSCS`(53), `HSCR`(54), `HSZ`(55), `SPD`(56), `PLSY`(57), `PWM`(58), `PLSR`(59), `DSZR`(150), `ZRN`(156), `PLSV`(157), `DRVI`(158), `DRVA`(159), `HCMOV`(189), `HSCT`(280)
- **Convenience & Misc:** `SER`(61), `ABSD`(62), `INCD`(63), `TIMR`(64), `STMR`(65), `ALT`(66), `RAMP`(67), `SEGD`(73), `GRY`(170), `GBIN`(171), `RND`(184), `DUTY`(186), `CRC`(188)
- **Floating Point (`E*`, 32-bit):** `ECMP`(110), `EZCP`(111), `EMOV`(112), `EBCD`(118), `EBIN`(119), `EADD`(120), `ESUB`(121), `EMUL`(122), `EDIV`(123), `EXP`(124), `LOGE`(125), `LOG10`(126), `ESQR`(127), `ENEG`(128), `INT`(129), `SIN`(130), `COS`(131), `TAN`(132), `ASIN`(133), `ACOS`(134), `ATAN`(135), `RAD`(136), `DEG`(137)
- **Clock / RTC:** `TCMP`(160), `TZCP`(161), `TADD`(162), `TSUB`(163), `HTOS`(164), `STOH`(165), `TRD`(166), `TWR`(167), `HOUR`(169)
- **Contact Comparisons:** `LD=`(224), `LD>`(225), `LD<`(226), `LD<>`(228), `LD<=`(229), `LD>=`(230), `AND=`(232), `AND>`(233), `AND<`(234), `AND<>`(236), `AND<=`(237), `AND>=`(238), `OR=`(240), `OR>`(241), `OR<`(242), `OR<>`(244), `OR<=`(245), `OR>=`(246)
- **Peripherals & Comm:** `FROM`(78, ENET Modbus Client Read), `TO`(79, ENET Modbus Client Write), `RS`(80), `PRUN`(81), `ASCI`(82), `HEX`(83), `RS2`(87), `RD3A`(176, AD Read), `WR3A`(177, DA Write), `IVCK`(270), `ADPRW`(276, RS485 Modbus RTU Master)

### Unsupported Instructions (Triggers `6506` Fault — DO NOT USE)
`REFF`(51), `MTR`(52), `IST`(60), `ROTC`(68), `TKY`(70), `HKY`(71), `DSW`(72), `SEGL`(74), `ARWS`(75), `ASC`(76), `PR`(77), `CCD`(84), `VRRD`(85), `VRSC`(86), `PID`(88), `ESTR`(117), `DVIT`(151), `TBL`(152), `ABS`(155), `COMRD`(182), all string ops `STR/VAL/$+/LEN/RIGHT/LEFT/MIDR/MIDW/INSTR/$MOV`(200–209), `IVDR/IVRD/IVWR/IVBWR`(271–274), `RBFM/WBFM`(278–279), extended file register ops `LOADR..INITER`(290–295), CF card ops `FLCRT..FLSTRD`(300–305).

---

## 4. Key Special Relays (`M8000+`) & Registers (`D8000+`)

| Device | Meaning |
| :--- | :--- |
| `M8000` / `M8001` | RUN monitor (ON in RUN) / STOP monitor (ON in STOP) |
| `M8002` / `M8003` | First-scan init pulse (NO / NC) |
| `M8004` | Any error active |
| `M8011` / `M8012` / `M8013` / `M8014` | Clock pulses: `10 ms` / `100 ms` / `1 s` / `1 min` |
| `M8016` / `M8018` | Freeze RTC display / RTC present & valid |
| `M8020` / `M8021` / `M8022` / `M8029` | Zero / Borrow / Carry / Instruction execution complete |
| `M8034` / `M8039` (`D8039`) | Disable all outputs / Constant scan mode |
| `M8170..M8175` | Pulse capture flags for `X0..X5` (require `EI` and manual `RST M817x`) |
| `M8410` | **Selects `ADPRW` port:** `OFF` = RS485-1 (`D8400`), `ON` = RS485-2 (`D8420`) |
| `M8404` | ENET (W5500) Ready |
| `D8000` | Watchdog timer (`ms`, default `200`) |
| `D8010` / `D8011` / `D8012` | Scan time current / min / max (`0.1 ms` units) |
| `D8013..D8019` | RTC: sec (`D8013`), min (`D8014`), hr (`D8015`), day (`D8016`), mon (`D8017`), yr (`D8018`), weekday (`D8019`) |
| `D8020` / `D8021` | Input filter `X0..X17` (`0..60 ms`) / `X20..X77` (`1..60 ms`), default `10 ms` |

---

## 5. Peripheral Programming Patterns

### A. Analog AD (`RD3A`) & DA (`WR3A`)
```text
RD3A m1 m2 s1   ; Read AD channel m1 (K0..K15) into s1 (D reg)
WR3A m1 m2 s1   ; Write s1 (D reg) to DA channel m1 (K0..K1)
```
- `m2` **must be a `D` register** (`m2` = upper limit, `m2+1` = lower limit, and for `RD3A`, `m2+2` = 1st-order lag filter `0..128`, recommended `50`).
- If `upper = lower = 0`, no scaling is performed (raw 12-bit `0..4095`).
- Out-of-range channel or non-`D` `m2` triggers `6706` / `6711` / `6712`.

### B. RS485 Modbus RTU Master (`ADPRW`)
- Configure format in `D8400` (RS485-1) or `D8420` (RS485-2):
  - `b0`: `0`=7-bit, `1`=8-bit (**use 8-bit for Modbus!**)
  - `b2..b1`: `00`=None, `01`=Odd, `11`=Even
  - `b3`: `0`=1 stop bit, `1`=2 stop bits
  - `b7..b4`: baud (`0111`=4800, `1000`=9600, `1001`=19200, `1010`=38400, `1011`=57600, `1101`=115200)
  - `b14..b12`: `000`=FX, `001`=RS, `010`=RS2, `011`=MODBUS
  - Example: `H3081` = Modbus (`011`), `9600` (`1000`), 1 stop, No parity, 8-bit (`8N1`). `H3071` = Modbus `4800 8N1`.
- Protocol mode: `D8401`/`D8421` = `H0` (Master) or `H10` (Slave).
- Select channel before `ADPRW`: `RST M8410` (RS485-1) or `SET M8410` (RS485-2). Max `ADPRW` payload = `254` bytes.

### C. Ethernet Modbus TCP/UDP Client (`FROM` / `TO`)
- Set `D8438 = K0` for **Modbus TCP** (up to 7 slave stations `1..7`), or `D8438 = K502` (server port) + `DMOV <IP_hex> D8436` for **Modbus UDP** (up to 247 slaves).
- `FROM m1 m2 D* n` (read) / `TO m1 m2 D* n` (write): `m1` high byte = Modbus function (`H01/H02/H03/H04/H05/H06/H10`), low byte = slave station (e.g., `H301` = FC03 slave 1, `H601` = FC06 slave 1); `m2` = slave register address; `n` = `1..255`.

### D. High-Speed Counters (`C235..C255`)
- Hardware `110 kHz`: single-phase `C235` (`X0`), `C238` (`X3`), `C241` (`X0`, R=`X1`), `C244` (`X0`, R=`X1`, S=`X6`); AB-phase `C251..C255` (`X0/X1` or `X3/X4`, 2× via `M8196/M8197`, 4× via `M8198/M8199`).
- Software `10 kHz`: all other `C236..C250`. Direction controlled by `M8235..M8250` (`OFF`=up, `ON`=down).

### E. CAN I/O Expansion Address Map
- `4AD4DA` (Sites 0–2): `D7100..D7127` | `8AD` (Site 3): `D7130..D7137` | `6PT` (Sites 4–5): `D7140..D7155` | `8NTC` (Site 6): `D7160..D7167` | `6TC` (Sites 7–8): `D7170..D7185` | `4WT` (Sites 9–10): `D7200..D7217`
- `8X8Y` (Sites 11–12): `X100..X117`, `Y100..Y117` | `16X16Y` (Sites 13–14): `X120..X157`, `Y120..Y157`.

---

## 6. Fault Detection Quick Reference

| Flag / Register | Behavior | Common Codes |
| :--- | :--- | :--- |
| `M8061` / `D8061` | **CPU STOP** (HW) | `6101` power-fail FLASH, `6102/6103` ext FLASH, `6105` watchdog (`D8000`), `6106` logic |
| `M8062` / `D8062` | Continues (CAN) | `6206..6216` CAN init/timeout/mismatch |
| `M8063` / `D8063` | Continues (Comm) | `6306..6315` RS485 config, `6340..6346` RS485-1 Modbus, `6360..6366` RS485-2 Modbus, `6368` ENET disabled, `6390..6399` ENET (see `D8418`: `753..1007`) |
| `M8064` / `D8064` | **CPU STOP** (Param) | `6401` program checksum/incomplete download (commit with `B`!), `6409` IO param error, `6411` `RD3A/WR3A` not enabled |
| `M8065` / `D8065` | **CPU STOP** (Syntax) | `6504` duplicate `Pn/In`/HSC, `6505` element out of range, `6506` unsupported instruction, `6507` `P63` used, `6510` bad `MC` |
| `M8066` / `D8066` | **CPU STOP** (Loop) | `6603` >12 `MPS`, `6605` >9 `STL`/stray `RET`, `6606` `IRET/SRET`, `6614/6615` missing `MPS/MPP`, `6623` missing `MC`, `6625..6630` `STL/CALL` |
| `M8067` / `D8067` | Continues (Runtime) | `6701` missing `CALL/CJ` target, `6706` operand out of range, `6710` `SFWR`, `6711` AD range, `6712` DA range, `6715` NTC open circuit |
