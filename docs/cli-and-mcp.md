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
