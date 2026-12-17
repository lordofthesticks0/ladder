# System Architecture

`ladder` separates **transport**, **vendor protocol/driver**, **self-contained Ladder IR**, and **human/agent frontends** (localhost visual IDE, CLI, and MCP server) so new PLC families can be added cleanly without changing the UI, CLI, or MCP layer.

## High-Level Flow

```mermaid
flowchart LR
    Human["Human / Browser"] --> WebUI["web/server.py + ui/ (Localhost IDE)"]
    HumanTerm["Human / Shell"] --> CLI["cli.py (Typer CLI)"]
    Agent["AI Agent"] --> MCP["mcp_server.py (MCPServer)"]

    WebUI --> Registry["core/registry.py (DriverRegistry)"]
    CLI --> Registry
    MCP --> Registry

    Registry --> OmronDrv["drivers/omron/ (OmronCP1EDriver)"]
    Registry --> EasyconDrv["drivers/easycon/ (EasyconFX3UEDriver)"]
    Registry --> OpenPlcDrv["drivers/openplc/ (OpenPlcDriver Modbus TCP/RTU)"]

    OmronDrv --> CoreABC["core/driver.py + core/ladder_ir.py"]
    EasyconDrv --> CoreABC
    OpenPlcDrv --> CoreABC
```

## Package Breakdown

### 1. Core Layer (`src/ladder/core/`)

- [models.py](../src/ladder/core/models.py) — Normalized Pydantic v2 models shared across all vendors:
  - `TransportType` (`usb`, `serial`, `ethernet_udp`, `ethernet_tcp`, `mock`)
  - `PlcMode` (`run`, `monitor`, `program`, `unknown`)
  - `MemoryDataType` (`word`, `bit`, `dword`)
  - `DiscoveredDevice`, `UsbDeviceDescriptor`, `UsbEndpointInfo`
  - `PlcInfo`, `PlcStatus`, `MemoryAddress`, `ReadResult`, `WriteResult`, `ProbeAttempt`
- [driver.py](../src/ladder/core/driver.py) — Abstract contracts (`PlcTransport`, `PlcDriver`), capability manifest hook (`capabilities()`), and Ladder IR hooks (`read_ladder_ir`, `compile_ladder_ir`, `write_ladder_ir`).
- [ladder_ir.py](../src/ladder/core/ladder_ir.py) — Self-contained driver manifest & visual Ladder Diagram IR (`DriverCapabilities`, `InstructionSpec`, `MemoryAreaSpec`, `ConnectionFieldSpec`, `LadderProgram`, `LadderRung`, `LadderNode`, `LadderCompileResult`).
- [registry.py](../src/ladder/core/registry.py) — `DriverRegistry` (`register`, `get`, `list_drivers`, `discover_all`) with module-level `registry`.
- [host_usb.py](../src/ladder/core/host_usb.py) — OS-agnostic host USB diagnostics (`query_host_usb_devices`, `scan_linux_sysfs_usb`, `diagnose_usb_access_failure`).
- [pnp_windows.py](../src/ladder/core/pnp_windows.py) — Windows `Win32_PnPEntity` + `Get-PnpDeviceProperty` + HVCI (`Win32_DeviceGuard`) inspection.

### 2. Built-in Drivers (`src/ladder/drivers/`)

- **`omron/`** (`OmronCP1EDriver`) — USB bulk transport (`pyusb` + `libusb`), Toolbus `0xAB` framing, FINS codec, CP1E memory map, and UM ladder encoder/decoder (`um.py`).
- **`easycon/`** (`EasyconFX3UEDriver`) — Ethernet TCP `5556` transport, FX framing (`E00`/`E01`/`E10`/`E11`/`E7`/`E8`/`B`), FX3U memory map, and bytecode encoder/decoder (`program.py`).
- **`openplc/`** (`OpenPlcDriver`) — Hardware-agnostic Modbus TCP & RTU driver (`pymodbus`), OpenPLC IEC 61131-3 <-> Modbus register mapping (`memory_map.py`), and ST code generator (`ladder_codec.py`).

### 3. Frontends (`src/ladder/` & `ui/`)

- [web/server.py](../src/ladder/web/server.py) — Localhost FastAPI server (`ladder ui`) serving `/api/*` and the compiled React/Vite visual Ladder IDE (`ui/` -> `src/ladder/web/static/`).
- [cli.py](../src/ladder/cli.py) — Typer CLI (`ladder`) with Rich tables and `--json` automation mode.
- [mcp_server.py](../src/ladder/mcp_server.py) — `MCPServer("ladder")` stdio server (`ladder-mcp`) exposing structured read/write tools to AI agents.

## Adding a New PLC Driver

1. Create a package under `src/ladder/drivers/<vendor>/`.
2. Implement a `PlcTransport` (e.g., USB, serial, or TCP/UDP socket) or reuse an existing one.
3. Implement a `PlcDriver` subclass, decorate it with `@registry.register`, and import it from `src/ladder/drivers/__init__.py`.
4. Add unit tests using an in-memory mock `PlcTransport` (see [development-and-testing.md](development-and-testing.md)).
5. Expose vendor-specific subcommands in `cli.py` and read/write tools in `mcp_server.py` (with explicit `--yes` / `confirm=True` guards on any mutating operations).
