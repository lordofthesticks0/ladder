# System Architecture

`openplc` separates **transport**, **vendor protocol/driver**, **unified PLC abstractions**, and **human/agent frontends** so new PLC families can be added cleanly without changing the CLI or MCP surface.

## High-Level Flow

```mermaid
flowchart LR
    Human["Human / Shell"] --> CLI["cli.py (Typer CLI)"]
    Agent["AI Agent"] --> MCP["mcp_server.py (MCPServer)"]

    CLI --> Registry["core/registry.py (DriverRegistry)"]
    MCP --> Registry
    CLI --> OmronDrv["drivers/omron/cp1e.py (OmronCP1EDriver)"]
    MCP --> OmronDrv

    Registry --> OmronDrv
    OmronDrv --> CoreABC["core/driver.py (PlcDriver & PlcTransport)"]
    OmronDrv --> FINS["drivers/omron/fins.py (FINS Codec)"]
    OmronDrv --> UM["drivers/omron/um.py (UM Ladder Decoder)"]
    OmronDrv --> Framing["drivers/omron/usb_framing.py (Toolbus 0xAB)"]
    OmronDrv --> UsbTx["drivers/omron/usb_transport.py (pyusb / libusb)"]

    UsbTx --> HostUSB["core/host_usb.py (Win32 / Linux / macOS Diagnostics)"]
    HostUSB --> WinPnP["core/pnp_windows.py (Windows PnP + HVCI)"]
    UsbTx --> PLC["Physical PLC (Omron CP1E-E20SDR-A)"]
```

## Package Breakdown

### 1. Core Layer (`src/openplc/core/`)

- [models.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/core/models.py) — Normalized Pydantic v2 models shared across all vendors:
  - `TransportType` (`usb`, `serial`, `ethernet_udp`, `ethernet_tcp`, `mock`)
  - `PlcMode` (`run`, `monitor`, `program`, `unknown`)
  - `MemoryDataType` (`word`, `bit`, `dword`)
  - `DiscoveredDevice`, `UsbDeviceDescriptor`, `UsbEndpointInfo`
  - `PlcInfo`, `PlcStatus`, `MemoryAddress`, `ReadResult`, `WriteResult`, `ProbeAttempt`
- [driver.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/core/driver.py) — Abstract contracts and exception hierarchy:
  - Exceptions: `PlcDriverError`, `PlcTransportError`, `PlcAccessDeniedError`, `PlcProtocolError`
  - `PlcTransport`: `is_open`, `open()`, `close()`, `exchange()`, context manager
  - `PlcDriver`: `discover()`, `connect()`, `disconnect()`, `get_info()`, `get_status()`, `read_memory()`, `write_memory()`, `read_bit()`, `write_bit()`, `raw_exchange()`, context manager
- [registry.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/core/registry.py) — `DriverRegistry` (`register`, `get`, `list_drivers`, `discover_all`) with module-level `registry`.
- [host_usb.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/core/host_usb.py) — OS-agnostic host USB diagnostics (`query_host_usb_devices`, `scan_linux_sysfs_usb`, `diagnose_usb_access_failure`).
- [pnp_windows.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/core/pnp_windows.py) — Windows `Win32_PnPEntity` + `Get-PnpDeviceProperty` + HVCI (`Win32_DeviceGuard`) inspection.

### 2. Omron CP1E Driver (`src/openplc/drivers/omron/`)

- [memory_map.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/memory_map.py) — CP1E-E20SDR-A area definitions (`CIO`, `WR`, `HR`, `AR`, `DM`, `TIM`, `CNT`), aliases, FINS word/bit area codes, and `validate_cp1e_address()`.
- [fins.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/fins.py) — Pure-Python FINS header/command builders (`05 01`, `06 01`, `01 01`, `01 02`, `03 06`, `04 01`, `04 02`), `FINS_END_CODES` table, and response parsers.
- [usb_framing.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/usb_framing.py) — `OmronToolbusFraming` (verified live default), `OmronAbFraming`, `HostLinkFraming`, `LengthPrefixFraming`, `RawFinsFraming`, and read-only probe plan builders.
- [usb_transport.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/usb_transport.py) — `OmronUsbTransport(PlcTransport)` and `inspect_usb_device()` using `pyusb` + `libusb-package`, with Bulk IN ZLP handling and stale-packet draining.
- [um.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/um.py) — `UmInstruction`, `UmProgramInfo`, `decode_cp1e_um()`, and `render_ladder_text()`.
- [cp1e.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/drivers/omron/cp1e.py) — `@registry.register` `OmronCP1EDriver(PlcDriver)` tying transport, framing, FINS, and UM inspection together.

### 3. Frontends (`src/openplc/`)

- [cli.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/cli.py) — Typer CLI (`openplc`) with Rich tables and `--json` automation mode.
- [mcp_server.py](file:///c:/Users/fachr/Projects/openplc/src/openplc/mcp_server.py) — `MCPServer("openplc")` stdio server (`openplc-mcp`) exposing structured read/write tools to AI agents.

## Adding a New PLC Driver

1. Create a package under `src/openplc/drivers/<vendor>/`.
2. Implement a `PlcTransport` (e.g., USB, serial, or TCP/UDP socket) or reuse an existing one.
3. Implement a `PlcDriver` subclass, decorate it with `@registry.register`, and import it from `src/openplc/drivers/__init__.py`.
4. Add unit tests using an in-memory mock `PlcTransport` (see [development-and-testing.md](development-and-testing.md)).
5. Expose vendor-specific subcommands in `cli.py` and read/write tools in `mcp_server.py` (with explicit `--yes` / `confirm=True` guards on any mutating operations).
