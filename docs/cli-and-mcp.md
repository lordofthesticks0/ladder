# CLI & MCP Server Reference

`ladder` provides both a Typer CLI (`ladder`) for terminal workflows and a stdio MCP server (`ladder-mcp`) for AI agents.

---

## 1. CLI Reference (`ladder`)

### Global Discovery & Localhost UI

```bash
uv run ladder discover [--json]
uv run ladder ui [--host 127.0.0.1] [--port 8765] [--no-browser]
```

Runs `DriverRegistry.discover_all()`. Attempts `libusb` enumeration first and enriches/falls back with OS-specific host diagnostics (Windows PnP + HVCI, Linux `/sys/bus/usb/devices` + `udev`, macOS `ioreg`).

### Omron Subcommands (`ladder omron ...`)

| Command | Description | Options |
| :--- | :--- | :--- |
| `ladder omron inspect` | Inspect USB descriptors, endpoints, and `libusb` readiness | `--vid`, `--pid`, `--json` |
| `ladder omron probe` | Run read-only FINS/Toolbus/Host-Link framing probes and save JSON trace to `captures/` | `--captures-dir`, `--timeout` (default `300` ms), `--stop-on-reply/--no-stop-on-reply` |
| `ladder omron info` | Read CPU model & firmware version (`FINS 05 01`) | — |
| `ladder omron status` | Read CPU mode (`run`/`monitor`/`program`) & fault flags (`FINS 06 01`) | — |
| `ladder omron ladder` | Read & decode User Memory ladder program (`FINS 03 06`) | `--json`, `--raw` (prints 32-bit UM table) |
| `ladder omron backup <PATH>` | Back up User Memory (`.bin` + `.json` SHA-256 sidecar) | — |
| `ladder omron restore <PATH>` | Restore a backed-up UM `.bin` to the PLC with readback verification | `--monitor`, `--yes` (required for live write) |
| `ladder omron stop` | Switch PLC CPU to `PROGRAM` mode (`FINS 04 02`) | `--yes` (required) |
| `ladder omron run` | Switch PLC CPU to `RUN` or `MONITOR` mode (`FINS 04 01`) | `--monitor`, `--yes` (required) |
| `ladder omron read <AREA> <ADDR>` | Read 16-bit words from `CIO`, `DM`, `WR`, `HR`, `AR`, `TIM`, `CNT` | `--count / -c` (default `1`) |
| `ladder omron write <AREA> <ADDR> <VALS...>` | Write 16-bit words (decimal or `0x` hex) | `--yes` (required to execute live; otherwise dry-run only) |

#### Example Live Outputs

```bash
uv run ladder omron ladder --raw
```

```text
Program: NewProgram1  (336 bytes / 84 words, magic=0xA5A55A5A)

Ladder Diagram:
|--[ CIO 0.00 ]--( CIO 100.00 )--|
|--[ END(001) ]--|

Mnemonics:
  000: LD CIO 0.00
  001: OUT CIO 100.00
  002: END(001)
```

### Easycon FX3UE Subcommands (`ladder easycon ...`)

| Command | Description | Options |
| :--- | :--- | :--- |
| `ladder easycon probe` | Run read-only TCP `5556` probes and save JSON trace to `captures/` | `--host`, `--port`, `--captures-dir`, `--timeout` |
| `ladder easycon info` | Read CPU model, firmware, RTC, IP, MAC, and scan time (`E00 0x8000`) | `--host`, `--port` |
| `ladder easycon status` | Read CPU mode (`run`/`program`) and fault flags (`M8000..`, `D8061..`) | `--host`, `--port` |
| `ladder easycon read <AREA> <ADDR>` | Read registers or bit-packed words (`D`, `SD`, `T`, `C`, `C32`, `M`, `SM`, `X`, `Y`, `S`, `CC`) | `--count / -c`, `--host`, `--port` |
| `ladder easycon write <AREA> <ADDR> <VALS...>` | Write registers via `E10` (dry-run unless `--yes` is passed) | `--yes`, `--host`, `--port` |
| `ladder easycon ladder` | Read & decode compiled FX3U ladder (`E01 0x805C`) | `--json`, `--raw`, `--limit`, `--host`, `--port` |
| `ladder easycon backup <PATH>` | Back up compiled ladder (`.bin` + `.json` sidecar) read-only | `--host`, `--port` |
| `ladder easycon stop` | Switch Easycon CPU to `STOP` mode (`E7 2560` / `M8037 ON`) | `--yes` (required), `--host`, `--port` |
| `ladder easycon run` | Switch Easycon CPU to `RUN` mode (`M8037 OFF` + `M8035/M8036 ON`) | `--yes` (required), `--host`, `--port` |
| `ladder easycon force <DEV> <STATE>` | Force a single FX3U bit ON (`E7`) or OFF (`E8`) | `--yes` (dry-run otherwise), `--host`, `--port` |
| `ladder easycon restore <PATH>` | Restore a backed-up `.bin` ladder image via `E11` + `B` commit | `--yes` (required), `--no-run`, `--host`, `--port` |
| `ladder easycon upload <PATH>` | Compile a mnemonic ladder text file and upload via `E11` + `B` commit | `--yes` (dry-run otherwise), `--no-run`, `--host`, `--port` |

### OpenPLC / Modbus Subcommands (`ladder openplc ...`)

| Command | Description | Options |
| :--- | :--- | :--- |
| `ladder openplc info` | Connect and report Modbus TCP/RTU target metadata | `--transport tcp\|rtu`, `--host`, `--port`, `--serial-port`, `--baudrate`, `--unit-id` |
| `ladder openplc status` | Read-only probe to verify Modbus target responsiveness | `--transport`, `--host`, `--port`, `--serial-port`, `--baudrate`, `--unit-id` |
| `ladder openplc read <AREA> <ADDR>` | Read `COIL`, `QX`, `DI`, `IX`, `IR`, `IW`, `QW`, `MW`, `MD`, `HR` | `--count / -c`, `--transport`, `--host`, `--port`, `--serial-port`, `--baudrate`, `--unit-id` |
| `ladder openplc write <AREA> <ADDR> <VALS...>` | Write writable registers/coils (dry-run unless `--yes`) | `--yes`, `--transport`, `--host`, `--port`, `--serial-port`, `--baudrate`, `--unit-id` |
| `ladder openplc read-bit <AREA> <WORD> <BIT>` | Read single boolean bit | `--transport`, `--host`, `--port`, `--serial-port`, `--baudrate`, `--unit-id` |
| `ladder openplc write-bit <AREA> <WORD> <BIT> <STATE>` | Write single boolean bit (`1/0`, `on/off`, dry-run unless `--yes`) | `--yes`, `--transport`, `--host`, `--port`, `--serial-port`, `--baudrate`, `--unit-id` |
| `ladder openplc export-st <LADDER_JSON>` | Compile `.ladder.json` into OpenPLC IEC 61131-3 `.st` | `--out / -o` |

---

## 2. MCP Server Reference (`ladder-mcp`)

The MCP server (`src/ladder/mcp_server.py`) uses `mcp.server.mcpserver.MCPServer` over stdio transport.

### Registered Tools

| Tool | Arguments | Mutating? | Safety Guard |
| :--- | :--- | :--- | :--- |
| `discover_plcs` | — | No | Read-only |
| `omron_inspect_usb` | `vid=0x0590`, `pid=0x005B` | No | Read-only |
| `omron_get_info` | — | No | Read-only |
| `omron_get_status` | — | No | Read-only |
| `omron_read_ladder` | — | No | Read-only |
| `omron_backup_um` | `path: str` | No | Read-only from PLC; writes local `.bin`/`.json` |
| `omron_restore_um` | `path: str`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; verifies SHA-256 & readback |
| `omron_read_memory` | `area: str`, `address: int`, `count: int = 1` | No | CP1E bounds-checked |
| `omron_read_bit` | `area: str`, `word: int`, `bit: int` | No | CP1E bounds-checked |
| `omron_write_memory` | `area: str`, `address: int`, `values: list[int]`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; CP1E bounds-checked |
| `omron_write_bit` | `area: str`, `word: int`, `bit: int`, `value: bool`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; CP1E bounds-checked |
| `easycon_get_info` | `host="192.168.1.10"`, `port=5556` | No | Read-only (`E00 0x8000`) |
| `easycon_get_status` | `host="192.168.1.10"`, `port=5556` | No | Read-only (`M8000..` / `D8061..`) |
| `easycon_read_memory` | `area: str`, `address: int`, `count: int = 1`, `host`, `port` | No | FX3U bounds-checked |
| `easycon_read_bit` | `area: str`, `word: int`, `bit: int`, `host`, `port` | No | FX3U bounds-checked |
| `easycon_read_ladder` | `host="192.168.1.10"`, `port=5556` | No | Read-only (`E01 0x805C`) |
| `easycon_backup_program` | `path: str`, `host="192.168.1.10"`, `port=5556` | No | Read-only from PLC; writes local `.bin`/`.json` |
| `easycon_write_memory` | `area`, `address`, `values`, `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; rejects read-only `X` |
| `easycon_write_bit` | `area`, `word`, `bit`, `value`, `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; rejects read-only `X` |
| `easycon_force_coil` | `device`, `value`, `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; uses `E7`/`E8` |
| `easycon_stop` | `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True` |
| `easycon_run` | `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True` |
| `easycon_restore_program` | `path`, `resume_run=True`, `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; verifies status & readback |
| `easycon_upload_ladder` | `instructions`, `resume_run=True`, `host`, `port`, `confirm: bool = False` | **Yes** | Refuses unless `confirm=True`; encodes & verifies readback |
| `openplc_get_info` | `transport_mode="tcp"`, `host`, `port`, `serial_port`, `baudrate`, `unit_id` | No | Read-only |
| `openplc_read_memory` | `area`, `address`, `count=1`, `transport_mode`, `host`, `port`, `serial_port`, `baudrate`, `unit_id` | No | Read-only |
| `openplc_write_memory` | `area`, `address`, `values`, `transport_mode`, `host`, `port`, `serial_port`, `baudrate`, `unit_id`, `confirm=False` | **Yes** | Refuses unless `confirm=True`; rejects read-only `IX`/`DI`/`IW`/`IR` |
| `openplc_read_bit` | `area`, `word`, `bit`, `transport_mode`, `host`, `port`, `serial_port`, `baudrate`, `unit_id` | No | Read-only |
| `openplc_write_bit` | `area`, `word`, `bit`, `value`, `transport_mode`, `host`, `port`, `serial_port`, `baudrate`, `unit_id`, `confirm=False` | **Yes** | Refuses unless `confirm=True`; rejects read-only areas |
| `openplc_compile_ladder_st` | `program: dict` (`LadderProgram` JSON) | No | Pure compile to IEC 61131-3 ST |

### Example MCP Client Configuration

```json
{
  "mcpServers": {
    "ladder": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/ladder", "ladder-mcp"]
    }
  }
}
```
