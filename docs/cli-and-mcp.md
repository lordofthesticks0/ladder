# CLI & MCP Server Reference

`openplc` provides both a Typer CLI (`openplc`) for terminal workflows and a stdio MCP server (`openplc-mcp`) for AI agents.

---

## 1. CLI Reference (`openplc`)

### Global Discovery

```bash
uv run openplc discover [--json]
```

Runs `DriverRegistry.discover_all()`. Attempts `libusb` enumeration first and enriches/falls back with OS-specific host diagnostics (Windows PnP + HVCI, Linux `/sys/bus/usb/devices` + `udev`, macOS `ioreg`).

### Omron Subcommands (`openplc omron ...`)

| Command | Description | Options |
| :--- | :--- | :--- |
| `openplc omron inspect` | Inspect USB descriptors, endpoints, and `libusb` readiness | `--vid`, `--pid`, `--json` |
| `openplc omron probe` | Run read-only FINS/Toolbus/Host-Link framing probes and save JSON trace to `captures/` | `--captures-dir`, `--timeout` (default `300` ms), `--stop-on-reply/--no-stop-on-reply` |
| `openplc omron info` | Read CPU model & firmware version (`FINS 05 01`) | — |
| `openplc omron status` | Read CPU mode (`run`/`monitor`/`program`) & fault flags (`FINS 06 01`) | — |
| `openplc omron ladder` | Read & decode User Memory ladder program (`FINS 03 06`) | `--json`, `--raw` (prints 32-bit UM table) |
| `openplc omron backup <PATH>` | Back up User Memory (`.bin` + `.json` SHA-256 sidecar) | — |
| `openplc omron restore <PATH>` | Restore a backed-up UM `.bin` to the PLC with readback verification | `--monitor`, `--yes` (required for live write) |
| `openplc omron stop` | Switch PLC CPU to `PROGRAM` mode (`FINS 04 02`) | `--yes` (required) |
| `openplc omron run` | Switch PLC CPU to `RUN` or `MONITOR` mode (`FINS 04 01`) | `--monitor`, `--yes` (required) |
| `openplc omron read <AREA> <ADDR>` | Read 16-bit words from `CIO`, `DM`, `WR`, `HR`, `AR`, `TIM`, `CNT` | `--count / -c` (default `1`) |
| `openplc omron write <AREA> <ADDR> <VALS...>` | Write 16-bit words (decimal or `0x` hex) | `--yes` (required to execute live; otherwise dry-run only) |

#### Example Live Outputs

```bash
uv run openplc omron ladder --raw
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

### Easycon FX3UE Subcommands (`openplc easycon ...`)

| Command | Description | Options |
| :--- | :--- | :--- |
| `openplc easycon probe` | Run read-only TCP `5556` probes and save JSON trace to `captures/` | `--host`, `--port`, `--captures-dir`, `--timeout` |
| `openplc easycon info` | Read CPU model, firmware, RTC, IP, MAC, and scan time (`E00 0x8000`) | `--host`, `--port` |
| `openplc easycon status` | Read CPU mode (`run`/`program`) and fault flags (`M8000..`, `D8061..`) | `--host`, `--port` |
| `openplc easycon read <AREA> <ADDR>` | Read registers or bit-packed words (`D`, `SD`, `T`, `C`, `C32`, `M`, `SM`, `X`, `Y`, `S`, `CC`) | `--count / -c`, `--host`, `--port` |
| `openplc easycon write <AREA> <ADDR> <VALS...>` | Write registers via `E10` (dry-run unless `--yes` is passed) | `--yes`, `--host`, `--port` |
| `openplc easycon ladder` | Read & decode compiled FX3U ladder (`E01 0x805C`) | `--json`, `--raw`, `--limit`, `--host`, `--port` |
| `openplc easycon backup <PATH>` | Back up compiled ladder (`.bin` + `.json` sidecar) read-only | `--host`, `--port` |
| `openplc easycon stop` | Switch Easycon CPU to `STOP` mode (`E7 2560` / `M8037 ON`) | `--yes` (required), `--host`, `--port` |
| `openplc easycon run` | Switch Easycon CPU to `RUN` mode (`M8037 OFF` + `M8035/M8036 ON`) | `--yes` (required), `--host`, `--port` |
| `openplc easycon force <DEV> <STATE>` | Force a single FX3U bit ON (`E7`) or OFF (`E8`) | `--yes` (dry-run otherwise), `--host`, `--port` |
| `openplc easycon restore <PATH>` | Restore a backed-up `.bin` ladder image via `E11` + `B` commit | `--yes` (required), `--no-run`, `--host`, `--port` |
| `openplc easycon upload <PATH>` | Compile a mnemonic ladder text file and upload via `E11` + `B` commit | `--yes` (dry-run otherwise), `--no-run`, `--host`, `--port` |

---

## 2. MCP Server Reference (`openplc-mcp`)

The MCP server (`src/openplc/mcp_server.py`) uses `mcp.server.mcpserver.MCPServer` over stdio transport.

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

### Example MCP Client Configuration

```json
{
  "mcpServers": {
    "openplc": {
      "command": "uv",
      "args": ["run", "--directory", "C:/Users/fachr/Projects/openplc", "openplc-mcp"]
    }
  }
}
```
