# Easycon FX3UE End-to-End Workflow Guide

This guide explains the complete, safe workflow for inspecting, backing up, editing, uploading, and restoring ladder programs on an **Easycon FX3UE** Ethernet PLC (`TCP 5556`) using `openplc` (CLI, Python API, or MCP).

---

## 1. High-Level Safe Workflow

```mermaid
flowchart LR
    A["1. Inspect PLC<br/>(info, status, ladder)"] --> B["2. Backup Ladder<br/>(.bin + .json SHA-256)"]
    B --> C["3. Edit Mnemonics<br/>(dry-run compile check)"]
    C --> D["4. Upload to PLC<br/>(STOP -> E11 -> B -> RUN)"]
    D --> E["5. Verify Status & I/O<br/>(readback + live scan)"]
    E -- "Issue / Rollback" --> F["6. Restore Backup<br/>(openplc easycon restore)"]
```

> [!IMPORTANT]
> Always take a fresh `.bin` backup before any ladder upload, and confirm physical outputs (`Y000..Y010`) are in a safe state because uploading momentarily switches the CPU to `STOP` and back to `RUN`.

---

## 2. Step-by-Step CLI Workflow

### Step 1 — Check Connectivity, Info, and Status (Read-Only)
```bash
openplc easycon info --host 192.168.1.10
openplc easycon status --host 192.168.1.10
openplc easycon ladder --host 192.168.1.10 --limit 30
```

### Step 2 — Save a Verified Binary Backup (Read-Only)
```bash
openplc easycon backup captures/easycon_backup.bin --host 192.168.1.10
```
This saves:
- `captures/easycon_backup.bin` — exact compiled FX3U bytecode starting at `E01 0x805C` through `END` (`0x000F`).
- `captures/easycon_backup.json` — SHA-256 hash, 92-byte parameter header (`0x8000..0x805B`), W5500 socket table, CPU info/status, and full decoded mnemonics.

### Step 3 — Prepare & Dry-Run Your Edited Ladder
Write your FX3U mnemonic instructions to a text file (one instruction per line, `#` comments allowed), for example `my_ladder.txt`:
```text
# Minimal safe test rung
LD M1534
OUT M1535
END
```
Run a **dry-run** first (no `--yes`, never touches the PLC):
```bash
openplc easycon upload my_ladder.txt --host 192.168.1.10
```
This compiles the mnemonics to 16-bit LE FX3U bytecode, round-trip verifies zero unknown tokens, and prints the step count, byte size, and SHA-256.

### Step 4 — Upload to the Live PLC (`--yes`)
```bash
openplc easycon upload my_ladder.txt --host 192.168.1.10 --yes
```
What `openplc` automatically does during upload:
1. Switches CPU to `STOP` (`E7 2560` / `M8037 ON`).
2. Unlocks program flash write mode (`E7 7660` / `M8118 ON`).
3. Erases the 32,000-step program area (`F71805C1FD5C0FF`).
4. Streams `E11` in `254`-byte (`0xFE`) chunks starting at `0x805C`, padding the final chunk with `0xFF`.
5. Exits program write mode (`E8 7660` / `M8118 OFF`).
6. Commits flash & recalculates the program checksum (`B` + `EEA2001FFFF`).
7. Switches CPU back to `RUN` (`E8 2560` + `E7 2360` + `E7 2460`).
8. Checks `get_status()` (aborts/raises on any fatal error) and reads back the full ladder to verify a bit-for-bit match.

### Step 5 — Test Live Data / Coils (Optional)
```bash
# Read/write data registers (E00 / E10)
openplc easycon read D 800 --count 2 --host 192.168.1.10
openplc easycon write D 7999 1234 --host 192.168.1.10 --yes

# Force a coil ON/OFF (E7 / E8)
openplc easycon force M1534 on --host 192.168.1.10 --yes
openplc easycon force M1534 off --host 192.168.1.10 --yes

# Manual Remote STOP / RUN
openplc easycon stop --host 192.168.1.10 --yes
openplc easycon run --host 192.168.1.10 --yes
```

### Step 6 — Instant Rollback / Restore from Backup
```bash
openplc easycon restore captures/easycon_backup.bin --host 192.168.1.10 --yes
```
Restores the exact original `.bin` image, commits flash, resumes `RUN`, and verifies readback.

---

## 3. Wire-Level Upload Sequence (GX Works2 Parity)

```mermaid
sequenceDiagram
    participant Host as openplc / GX Works2
    participant PLC as Easycon FX3UE (TCP 5556)

    Host->>PLC: 0x05 (ENQ)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: E7 2560 (Force ON M8037 - Remote STOP)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: E7 7660 (Force ON M8118 - Program Write Mode)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: F71805C1FD5C0FF (Erase 32k-step Program Area)
    PLC-->>Host: 0x06 (ACK)
    loop Every 254 bytes (0xFE) from 0x805C (final chunk 0xFF-padded)
        Host->>PLC: E11 <addr4> <len2> <hex_bytes>
        PLC-->>Host: 0x06 (ACK)
    end
    Host->>PLC: E8 7660 (Force OFF M8118 - Exit Write Mode)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: B (Commit Flash & Recalculate Program Checksum)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: EEA2001FFFF (End Online Write Session)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: E8 2560 + E7 2360 + E7 2460 (M8037 OFF, M8035/M8036 ON - Remote RUN)
    PLC-->>Host: 0x06 (ACK)
    Host->>PLC: E00 / E01 (Verify RUN, zero faults, & exact readback)
    PLC-->>Host: Status + Ladder Bytes
```

---

## 4. Python API & AI Agent (MCP) Workflow

### Python API
```python
from pathlib import Path
from openplc.drivers.easycon.fx3ue import EasyconFX3UEDriver

with EasyconFX3UEDriver(host="192.168.1.10", port=5556) as plc:
    # 1. Always back up first
    plc.backup_program(Path("captures/pre_edit_backup.bin"))

    # 2. Read current ladder mnemonics
    prog = plc.read_ladder()
    new_mnemonics = prog.mnemonics[:-1] + ["LD M1534", "OUT M1535", "END"]

    # 3. Dry-run compile check
    preview = plc.upload_ladder(new_mnemonics, dry_run=True)

    # 4. Live upload (STOP -> E11 -> B -> RUN + readback verification)
    result = plc.upload_ladder(new_mnemonics, dry_run=False)

    # 5. Rollback if needed
    plc.restore_program(Path("captures/pre_edit_backup.bin"))
```

### MCP Agent Tools (`openplc-mcp`)
Every mutating MCP tool refuses execution unless `confirm=True` is explicitly passed:
1. `easycon_get_info` / `easycon_get_status` / `easycon_read_ladder` (read-only)
2. `easycon_backup_program(path="captures/backup.bin")` (read-only on PLC)
3. `easycon_upload_ladder(instructions=[...], confirm=True)` or `easycon_restore_program(path=..., confirm=True)`
4. `easycon_write_memory(..., confirm=True)` / `easycon_write_bit(..., confirm=True)` / `easycon_force_coil(..., confirm=True)`
5. `easycon_stop(confirm=True)` / `easycon_run(confirm=True)`

---

## 5. Hardware Quirks & Safety Reminders

- **6-Socket W5500 Limit:** Always use `with EasyconFX3UEDriver(...) as plc:` so TCP `5556` sockets close immediately; opening a 7th concurrent socket returns `ECONNREFUSED`.
- **`0x82` Request STX:** All request frames must start with `0x82` (responses start with `0x02`).
- **Flash Commit (`B` + `EEA2001FFFF`):** Writing `E11` without `M8118` + `B` leaves the final STM32 2 KB flash page unflushed and triggers `M8064=ON, D8064=6401` (Program checksum error). `write_program_raw()` always executes the full GX Works2 sequence.
- **No Standalone `0x0000` (`NOP`):** Inserting raw `0x0000` before `END` triggers `M8065` (syntax error) on Easycon FX3UE. Always upload valid ladder rungs ending with `END` (`0x000F`).
- **Capturing New GX Works2 Traffic:** Use `python tools/easycon_tcp_proxy.py --listen-host 127.0.0.1 --listen-port 5556 --target-host 192.168.1.10 --target-port 5556` and temporarily point GX Works2 Connection Destination to `127.0.0.1`.
