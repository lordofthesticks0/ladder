# Ladder

**An actually-open, OS-agnostic PLC toolkit for humans and AI agents** — built by reverse-engineering proprietary PLC protocols in the open so engineers, researchers, and AI agents can inspect, edit, back up, and talk to industrial controllers without vendor-locked Windows-only software.

> [!WARNING]
> **Educational & Research Use Only — Warranty Disclaimer**
>
> **Ladder should only ever be used for educational and research purposes.** Communicating with or writing to commercial PLCs using reverse-engineered, third-party software **will most likely void manufacturer warranties** and can actuate connected hardware in unintended ways. Always capture a verified backup first, verify physical outputs are safe, and never deploy unverified logic to safety-critical or production machinery.

## Why Ladder?

Most PLC tooling locks basic inspection, memory access, and ladder editing behind proprietary Windows GUIs and undocumented USB/Ethernet protocols. **Ladder** documents and implements those protocols openly—and pairs them with a hardware-agnostic OpenPLC / Modbus driver and a localhost visual Ladder Diagram editor:

1. **Localhost Visual Ladder IDE (`ladder ui`)** — Browser-based visual Ladder Diagram editor, instruction palette, live I/O monitor, and register workbench served on `localhost:8765`, with the LD symbol renderer adapted from [OpenPLC Editor](https://github.com/Autonomy-Logic/openplc-editor) (GPL-3.0).
2. **CLI (`ladder`)** — Cross-platform terminal interface for discovery, USB/TCP/RTU diagnostics, memory & bit R/W, ladder decode/encode/backup/upload, and IEC 61131-3 ST export.
3. **MCP Server (`ladder-mcp`)** — Structured stdio tools for AI agents, enforcing explicit `confirm=True` safety guards on every write, force, mode switch, or ladder upload.

## Supported PLCs & Drivers

Every driver in `src/ladder/drivers/` is **self-contained**: it owns its transport framing, memory map, instruction catalog, and Ladder IR compiler/decoder.

| Driver | Vendor / Target | Transport | Memory & Bit R/W | Ladder Read / Compile / Write | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`openplc`** | **OpenPLC / Hardware-Agnostic Modbus** (OpenPLC Runtime, ESP32, Arduino, VFDs, generic Modbus slaves) | Modbus **TCP** (`:502`) & **RTU** (Serial/RS-485) | `COIL`, `QX`, `DI`, `IX`, `IR`, `IW`, `QW`, `MW`, `MD`, `HR` | Visual LD IR + IEC 61131-3 Structured Text (`.st`) export | **Verified (loopback + mock)** |
| **`omron_cp1e`** | **Omron `CP1E`** (`CP1E-E20SDR-A`) | USB (`0590:005B`, Toolbus `0xAB` + FINS) | `CIO`, `WR`, `HR`, `AR`, `DM`, `TIM`, `CNT` | Read, backup/restore, & in-place UM LD/LD NOT/OUT (`03 06`/`03 07`) | **Live-verified** |
| **`easycon_fx3ue`** | **Easycon `FX3UE`** (`FX3U`-compatible) | Ethernet TCP `5556` (`0x82` FX protocol) | `D`, `SD`, `T`, `C`, `C32`, `M`, `SM`, `X`, `Y`, `S`, `CC` | Read, decode, encode, upload & restore (`E01`/`E11`/`B`) | **Live-verified** |

## Quick Start

### 1. Install Backend, CLI & MCP (`uv`)

```bash
git clone https://github.com/lordofthesticks0/ladder.git
cd ladder
uv sync
```

### 2. Optional: Build or Develop the Visual UI (`bun`)

Pre-built static UI assets live under `src/ladder/web/static/`, so `uv run ladder ui` works immediately. If you modify files under `ui/`:

```bash
cd ui
bun install
bun run typecheck
bun run build
```

### 3. Launch the Localhost Visual Ladder IDE

```bash
uv run ladder ui
# Opens http://127.0.0.1:8765 (pass --no-browser or --port <N> as needed)
```

### 4. Basic CLI Commands

```bash
# Discover connected USB, Ethernet, and serial PLC candidates
uv run ladder discover

# OpenPLC / Hardware-Agnostic Modbus (TCP or RTU)
uv run ladder openplc info --host 127.0.0.1 --port 502
uv run ladder openplc read MW 0 --count 4
uv run ladder openplc write MW 0 42 --yes
uv run ladder openplc read-bit QX 0 0
uv run ladder openplc write-bit QX 0 0 1 --yes
uv run ladder openplc read HR 100 --transport rtu --serial-port /dev/ttyUSB0 --baudrate 9600

# Easycon FX3UE (Ethernet TCP 5556)
uv run ladder easycon info --host 192.168.1.10
uv run ladder easycon ladder --host 192.168.1.10
uv run ladder easycon backup captures/fx3ue_backup.bin --host 192.168.1.10
uv run ladder easycon upload my_ladder.txt --host 192.168.1.10          # dry-run
uv run ladder easycon upload my_ladder.txt --host 192.168.1.10 --yes    # live upload

# Omron CP1E (USB)
uv run ladder omron inspect
uv run ladder omron info
uv run ladder omron ladder --raw
uv run ladder omron backup captures/cp1e_backup.bin
uv run ladder omron read DM 0 --count 4
```

### 5. MCP Server (for AI Agents)

```bash
uv run ladder-mcp
```

See [docs/cli-and-mcp.md](docs/cli-and-mcp.md) for the complete list of CLI commands, MCP tools, and client JSON config.

## Contributing (Humans & AI Agents Welcome)

Because we are actively reverse-engineering proprietary PLC protocols in the open, contributions from both human engineers and AI coding agents are welcome:

- Follow the playbook in [docs/reverse_engineer.md](docs/reverse_engineer.md) to probe new hardware safely (read-only first, capture hex traces under `captures/`, document everything under `docs/`).
- Implement a self-contained driver under `src/ladder/drivers/<vendor>/` (`PlcDriver`, `capabilities()`, `read_ladder_ir()`, `compile_ladder_ir()`, `write_ladder_ir()`) so the localhost UI picks up your instructions and memory areas automatically.
- Add offline unit tests using mock/in-memory transports (`uv run pytest -v`).

## Safety Model

- **Read-only by default:** Discovery, probing, inspection, and backup commands never mutate PLC state.
- **Explicit confirmation on every write:** CLI mutations require `--yes`, MCP tools require `confirm=True`, and the localhost HTTP API rejects unconfirmed live writes with HTTP `400` and prompts via an explicit confirmation modal in the UI.
- **Backup before modifying:** Always capture `.bin` + `.json` (SHA-256) backups before touching program memory.

## Documentation

- [Documentation Index](docs/README.md) — Support matrix and roadmap
- [Architecture](docs/architecture.md) — Core abstractions, Ladder IR, localhost web server, and driver guide
- [OpenPLC / Modbus TCP & RTU Driver](docs/openplc-modbus.md) — IEC 61131-3 <-> Modbus mapping, CLI/MCP, and ST export
- [Setup & USB Drivers](docs/setup-and-drivers.md) — Python setup and Windows/Linux/macOS USB access
- [CLI & MCP Server Reference](docs/cli-and-mcp.md) — All `ladder` CLI commands and `ladder-mcp` tools
- [PLC Reverse-Engineering Guide](docs/reverse_engineer.md) — Playbook for safely reverse-engineering new PLCs
- **Easycon FX3UE:** [Workflow Guide](docs/easycon-fx3ue-workflow.md) · [Panduan Edit Efisien (ID)](docs/easycon-fx3ue-panduan-edit-efisien.md) · [Protocol Reference](docs/protocol-easycon-fx3ue-tcp.md) · [Program Bytecode](docs/easycon-fx3ue-program-format.md) · [Programming Manual (V2.8)](docs/easycon-fx3ue-programming-manual.md) · [Hardware Profile](docs/easycon-fx3ue.md)
- **Omron CP1E:** [USB & FINS Protocol](docs/protocol-omron-usb-fins.md) · [UM & Ladder Format](docs/omron-cp1e-um-format.md) · [Hardware Profile](docs/omron-cp1e-e20sdr-a.md)
- [Development & Testing](docs/development-and-testing.md) — Repo layout and offline `pytest` suite

## License & Attribution

- **Ladder** is licensed under the **GNU Affero General Public License v3.0** ([LICENSE](LICENSE)).
- The visual Ladder Diagram symbol geometry, palette, and contact/coil SVG renderer in `ui/src/openplc-ladder/` are adapted from **OpenPLC Editor** by **Autonomy Logic** ([Autonomy-Logic/openplc-editor](https://github.com/Autonomy-Logic/openplc-editor)), licensed under **GPL-3.0-only**.
- Standard IEC 61131-3 <-> Modbus register/coil mapping conventions follow **OpenPLC Runtime** ([Autonomy-Logic/openplc-runtime](https://github.com/Autonomy-Logic/openplc-runtime), `GPL-3.0-only`).
- See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full attribution details.
