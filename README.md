# openplc

A universal, OS-agnostic interface for communicating with and working on industrial PLCs—designed for both developers and AI agents, built incrementally one PLC family at a time.

## Current Target

- **Model:** Omron CP1E-E20SDR-A (live-verified over USB)
- **Interface:** USB (`VID_0590`, `PID_005B` — `OMRON-PLC`, Bulk IN `0x82` / Bulk OUT `0x01`)
- **Protocol:** FINS encapsulated in Omron Toolbus `0xAB` framing (`AB <len16_be> <FINS> <sum16_be>`)
- **Documentation:** See [docs/README.md](docs/README.md)

## Documentation

- [Documentation Index](docs/README.md) — Support matrix and roadmap
- [Architecture](docs/architecture.md) — Core abstractions, Omron driver layout, and adding new PLCs
- [Setup & USB Drivers](docs/setup-and-drivers.md) — Windows (`WinUSB` + HVCI), Linux (`udev`), and macOS (`libusb`)
- [Omron USB & FINS Protocol](docs/protocol-omron-usb-fins.md) — Verified USB descriptors, ZLP handling, and Toolbus `0xAB` + FINS specs
- [Omron CP1E UM & Ladder Format](docs/omron-cp1e-um-format.md) — FINS `03 06` User Memory layout and ladder bytecode decoding
- [Omron CP1E-E20SDR-A Profile](docs/omron-cp1e-e20sdr-a.md) — Hardware I/O, memory map, and live readings
- [CLI & MCP Server Reference](docs/cli-and-mcp.md) — Full CLI commands and `openplc-mcp` agent tools
- [Development & Testing](docs/development-and-testing.md) — Repo layout, `pytest` suite, and probing workflow

## Architecture

- **`src/openplc/core/`** — Vendor-agnostic PLC models (`PlcInfo`, `PlcStatus`, `ReadResult`, `WriteResult`, `DiscoveredDevice`), abstract `PlcTransport` / `PlcDriver`, `DriverRegistry`, and OS-agnostic USB host diagnostics (`host_usb.py` for Linux sysfs/udev, macOS IORegistry, and Windows PnP).
- **`src/openplc/drivers/omron/`** — Omron CP1E-E20SDR-A memory map, pure-Python FINS encoder/decoder (`05 01`, `06 01`, `01 01`, `01 02`, `04 01`, `04 02`), verified Toolbus `0xAB` USB framing + read-only probe planner, and `pyusb`/`libusb` bulk transport.
- **`src/openplc/cli.py`** — Typer CLI (`openplc`) for discovery, USB descriptor inspection, read-only protocol probing, and memory read/write.
- **`src/openplc/mcp_server.py`** — FastMCP (`MCPServer`) stdio server (`openplc-mcp`) exposing structured PLC tools to AI agents, with explicit `confirm=True` safety guards on all writes.

## Cross-Platform USB Setup

`openplc` uses `pyusb` + `libusb` across Windows, Linux, and macOS:

- **Linux:** Add a `udev` rule so non-root users can open the Omron USB device, then reload rules:
  ```text
  SUBSYSTEM=="usb", ATTRS{idVendor}=="0590", ATTRS{idProduct}=="005b", MODE="0660", GROUP="plugdev"
  ```
- **macOS:** Ensure `libusb` is available (`brew install libusb`, or bundled via `libusb-package`).
- **Windows:** Bind Microsoft's signed inbox **WinUSB** driver to `OMRON-PLC` (`0590:005B`) via **Zadig** (`Options -> List All Devices -> OMRON-PLC -> WinUSB -> Replace Driver`). This keeps Windows Memory Integrity (HVCI) enabled.

## Quick Start

```bash
uv sync --python 3.12
uv run openplc discover
uv run openplc omron inspect
uv run openplc omron info
uv run openplc omron status
```

### CLI Commands

- `uv run openplc discover [--json]` — Discover connected PLCs and report OS/libusb readiness.
- `uv run openplc omron inspect [--json]` — Inspect USB descriptors, bulk endpoints, and driver state for `0590:005B`.
- `uv run openplc omron probe [--timeout 300]` — Run safe read-only USB framing probes and log hex traces under `captures/`.
- `uv run openplc omron info` — Read CPU model and firmware version (`FINS 05 01`).
- `uv run openplc omron status` — Read CPU operating mode (`RUN`/`MONITOR`/`PROGRAM`) and error flags (`FINS 06 01`).
- `uv run openplc omron ladder [--raw] [--json]` — Read and inspect the current ladder program from User Memory (`FINS 03 06`).
- `uv run openplc omron read DM 0 --count 4` — Read 4 words from `D0..D3`.
- `uv run openplc omron write DM 0 42 [--yes]` — Dry-run by default; pass `--yes` to write live.

### MCP Server (for AI Agents)

Start the stdio MCP server with:

```bash
uv run openplc-mcp
```

Exposed tools: `discover_plcs`, `omron_inspect_usb`, `omron_get_info`, `omron_get_status`, `omron_read_ladder`, `omron_read_memory`, `omron_write_memory`, `omron_read_bit`, `omron_write_bit`.

## Repository Layout

- `src/openplc/` — Core abstractions, Omron CP1E driver, CLI, and MCP server
- `tests/` — Unit tests (`uv run pytest -v`)
- `docs/` — Hardware notes, USB descriptors, and protocol specifications
- `captures/` — USB packet captures and probe logs (`.pcap`/`.pcapng`/`.bin`/`.json`/`.log` gitignored)
- `tools/` — Ad-hoc research scripts
