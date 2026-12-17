# ladder

A universal, OS-agnostic interface for communicating with, inspecting, backing up, and editing industrial PLCs—designed for both engineers and AI agents via CLI (`ladder`), Python API, and MCP server (`ladder-mcp`).

## Supported PLCs

| Vendor | Family / Model | Transport | Memory R/W | Ladder Read / Edit / Upload | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Omron** | `CP1E` (`CP1E-E20SDR-A`) | USB (`0590:005B`, Toolbus `0xAB` + FINS) | Yes (`01 01` / `01 02`) | Read, backup & restore (`03 06` / `03 07`) | **Live-verified** |
| **Easycon** | `FX3UE` (`FX3U`-compatible) | Ethernet TCP `5556` (`0x82` FX protocol) | Yes (`E00` / `E10` / `E7`/`E8`) | Read, decode, encode, upload & restore (`E01` / `E11` / `B`) | **Live-verified** |

Adding a new PLC family requires implementing `PlcTransport` and `@registry.register` `PlcDriver` under `src/ladder/drivers/<vendor>/` (see [docs/reverse_engineer.md](docs/reverse_engineer.md) and [docs/architecture.md](docs/architecture.md)).

## Architecture

- **`src/ladder/core/`** — Vendor-agnostic models (`PlcInfo`, `PlcStatus`, `ReadResult`, `WriteResult`, `DiscoveredDevice`), abstract `PlcTransport` / `PlcDriver`, `DriverRegistry`, and cross-platform USB host diagnostics (`host_usb.py`, `pnp_windows.py`).
- **`src/ladder/drivers/omron/`** — Omron CP1E USB bulk transport, Toolbus `0xAB` framing, FINS codec, memory map, and User Memory (UM) ladder decoder/uploader.
- **`src/ladder/drivers/easycon/`** — Easycon FX3UE Ethernet TCP `5556` transport, FX framing (`E00`/`E01`/`E10`/`E11`/`E7`/`E8`/`F71`/`B`), memory map, and FX3U ladder decoder/encoder/uploader.
- **`src/ladder/cli.py`** — Typer CLI (`ladder`) with Rich output, `--json` mode, dry-run defaults, and `--yes` safety guards on all mutating commands.
- **`src/ladder/mcp_server.py`** — MCP stdio server (`ladder-mcp`) exposing structured PLC tools to AI agents, enforcing `confirm=True` on every write, force, mode change, or ladder upload.

## Quick Start

### Install

```bash
# With uv
uv sync --python 3.12

# Or with pip
python -m venv .venv
pip install -e .
```

### Discovery & Basic Commands

```bash
# Discover connected USB and Ethernet PLCs
ladder discover

# Easycon FX3UE (Ethernet TCP 5556)
ladder easycon info --host 192.168.1.10
ladder easycon status --host 192.168.1.10
ladder easycon ladder --host 192.168.1.10
ladder easycon backup captures/fx3ue_backup.bin --host 192.168.1.10
ladder easycon upload my_ladder.txt --host 192.168.1.10          # dry-run
ladder easycon upload my_ladder.txt --host 192.168.1.10 --yes    # live upload

# Omron CP1E (USB)
ladder omron inspect
ladder omron info
ladder omron status
ladder omron ladder --raw
ladder omron backup captures/cp1e_backup.bin
ladder omron read DM 0 --count 4
ladder omron write DM 0 42 --yes
```

### Safety Model

- **Read-only by default:** Inspection, probing, and backup commands never mutate PLC state.
- **Explicit confirmation on mutations:** CLI writes, bit forces, `STOP`/`RUN`, and ladder uploads require `--yes`; MCP tools require `confirm=True`.
- **Backup before write:** Always capture a verified `.bin` + `.json` (SHA-256) backup before modifying program memory.

### MCP Server (for AI Agents)

Start the stdio MCP server:

```bash
ladder-mcp
```

See [docs/cli-and-mcp.md](docs/cli-and-mcp.md) for the full list of CLI subcommands, MCP tools, and client configuration.

## Documentation

- [Documentation Index](docs/README.md) — Support matrix and roadmap
- [Architecture](docs/architecture.md) — Core abstractions and adding new PLC drivers
- [Setup & USB Drivers](docs/setup-and-drivers.md) — Python setup and Windows/Linux/macOS USB access
- [CLI & MCP Server Reference](docs/cli-and-mcp.md) — All `ladder` CLI commands and `ladder-mcp` tools
- [PLC Reverse-Engineering Guide](docs/reverse_engineer.md) — Playbook for safely reverse-engineering new PLCs
- **Easycon FX3UE:** [Workflow Guide](docs/easycon-fx3ue-workflow.md) · [Panduan Edit Efisien (ID)](docs/easycon-fx3ue-panduan-edit-efisien.md) · [Protocol Reference](docs/protocol-easycon-fx3ue-tcp.md) · [Program Bytecode](docs/easycon-fx3ue-program-format.md) · [Programming Manual (V2.8)](docs/easycon-fx3ue-programming-manual.md) · [Hardware Profile](docs/easycon-fx3ue.md)
- **Omron CP1E:** [USB & FINS Protocol](docs/protocol-omron-usb-fins.md) · [UM & Ladder Format](docs/omron-cp1e-um-format.md) · [Hardware Profile](docs/omron-cp1e-e20sdr-a.md)
- [Development & Testing](docs/development-and-testing.md) — Repo layout and offline `pytest` suite

## Repository Layout

- `src/ladder/` — Core abstractions, vendor drivers, CLI, and MCP server
- `tests/` — Offline unit & mock-transport tests (`pytest -v`)
- `docs/` — Protocol specs, workflows, programming references, and hardware profiles
- `captures/` — Local packet captures, probe logs, and binary backups (gitignored)
- `tools/` — Helper utilities (e.g., `tools/easycon_tcp_proxy.py` for passive TCP capture)
