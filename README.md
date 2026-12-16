# openplc

A universal interface for communicating with and working on industrial PLCs—designed for both developers and AI agents, built incrementally one PLC family at a time.

## Current Target

- **Model:** Omron CP1E-E20SDR-A
- **Interface:** USB (`VID_0590`, `PID_005B` — `OMRON SYSMAC PLC Device`)
- **Notes:** See [docs/omron-cp1e-e20sdr-a.md](docs/omron-cp1e-e20sdr-a.md)

## Architecture

- **`src/openplc/core/`** — Vendor-agnostic PLC models (`PlcInfo`, `PlcStatus`, `ReadResult`, `WriteResult`, `DiscoveredDevice`), abstract `PlcTransport` / `PlcDriver`, `DriverRegistry`, and Windows PnP diagnostics.
- **`src/openplc/drivers/omron/`** — Omron CP1E-E20SDR-A memory map, pure-Python FINS encoder/decoder (`05 01`, `06 01`, `01 01`, `01 02`, `04 01`, `04 02`), `0xAB` USB framing profiles + read-only probe planner, and `pyusb`/`libusb` bulk transport.
- **`src/openplc/cli.py`** — Typer CLI (`openplc`) for discovery, USB descriptor inspection, read-only protocol probing, and memory read/write.
- **`src/openplc/mcp_server.py`** — FastMCP stdio server (`openplc-mcp`) exposing structured PLC tools to AI agents, with explicit `confirm=True` safety guards on all writes.

## Quick Start

```powershell
uv sync --python 3.12
uv run openplc discover
uv run openplc omron inspect
```

### CLI Commands

- `uv run openplc discover [--json]` — Discover connected PLCs and report Windows/libusb readiness.
- `uv run openplc omron inspect [--json]` — Inspect USB descriptors, bulk endpoints, and driver state for `0590:005B`.
- `uv run openplc omron probe` — Run safe read-only FINS `05 01` framing probes and log hex traces under `captures/`.
- `uv run openplc omron info` — Read CPU model and firmware version (`FINS 05 01`).
- `uv run openplc omron status` — Read CPU operating mode (`RUN`/`MONITOR`/`PROGRAM`) and error flags (`FINS 06 01`).
- `uv run openplc omron read DM 0 --count 4` — Read 4 words from `D0..D3`.
- `uv run openplc omron write DM 0 42 [--yes]` — Dry-run by default; pass `--yes` to write live.

### MCP Server (for AI Agents)

Start the stdio MCP server with:

```powershell
uv run openplc-mcp
```

Exposed tools: `discover_plcs`, `omron_inspect_usb`, `omron_get_info`, `omron_get_status`, `omron_read_memory`, `omron_write_memory`, `omron_read_bit`, `omron_write_bit`.

## Repository Layout

- `src/openplc/` — Core abstractions, Omron CP1E driver, CLI, and MCP server
- `tests/` — Unit tests (`uv run pytest -v`)
- `docs/` — Hardware notes, USB descriptors, and protocol specifications
- `captures/` — USB packet captures and probe logs (`.pcap`/`.pcapng`/`.bin`/`.log` gitignored)
- `tools/` — Ad-hoc research scripts
