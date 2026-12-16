# Development & Testing

## Repository Layout

```text
openplc/
├── docs/                           # Architecture, setup, protocol, UM, and CLI/MCP docs
├── captures/                       # Local probe logs & packet captures (gitignored)
├── tools/                          # Ad-hoc reverse-engineering scripts
├── src/openplc/
│   ├── __init__.py
│   ├── cli.py                      # Typer CLI entry point (`openplc`)
│   ├── mcp_server.py               # MCP stdio server entry point (`openplc-mcp`)
│   ├── core/
│   │   ├── driver.py               # PlcTransport, PlcDriver, exception hierarchy
│   │   ├── host_usb.py             # Cross-platform USB diagnostics (Win32/Linux/macOS)
│   │   ├── models.py               # Pydantic data models
│   │   ├── pnp_windows.py          # Windows PnP & HVCI status queries
│   │   └── registry.py             # DriverRegistry
│   └── drivers/
│       └── omron/
│           ├── cp1e.py             # OmronCP1EDriver
│           ├── fins.py             # FINS frame builders, parsers, and end codes
│           ├── memory_map.py       # CP1E-E20SDR-A memory ranges & bounds validator
│           ├── um.py               # CP1E User Memory (UM) ladder decoder
│           ├── usb_framing.py      # Toolbus 0xAB, AB, Host Link, and probe plan builders
│           └── usb_transport.py    # pyusb/libusb bulk transport with ZLP handling
└── tests/
    ├── test_cp1e_driver.py         # End-to-end driver tests with MockCp1eTransport
    ├── test_fins.py                # FINS header/command codecs & bounds validation
    ├── test_host_usb.py            # Linux sysfs scan, OS diagnostics, probe raw capture
    ├── test_mcp_server.py          # MCP tool registration & confirm=True safety guards
    ├── test_um.py                  # FINS 03 06 & CP1E UM ladder decoding
    └── test_usb_framing.py         # Toolbus live capture, 0xAB framing, Host Link FCS
```

## Running the Test Suite

```bash
uv run pytest -v
```

All unit tests run **offline** without requiring physical PLC hardware.

## Offline Driver Testing (`MockCp1eTransport`)

`tests/test_cp1e_driver.py` demonstrates implementing `PlcTransport` in memory (`MockCp1eTransport`) to test FINS wrapping, unwrapping, memory reads/writes, bit reads/writes, and CP1E bounds checking without touching real outputs or hardware.

## Protocol Probing Workflow

When exploring a new Omron device or USB framing variant:

1. Keep probes **strictly read-only** (`05 01`, `06 01`, `03 06`, `01 01`).
2. Run `uv run openplc omron probe --timeout 300 --no-stop-on-reply` to test all candidate wrappers and save full `request_hex` / `response_hex` / hex dumps under `captures/`.
3. Note that `captures/*.json`, `*.pcap`, `*.pcapng`, `*.bin`, and `*.log` are gitignored so local hardware traces do not clutter commits.
4. Once a wire format is verified on hardware, add a real-capture regression test vector to `tests/test_usb_framing.py` or `tests/test_um.py` and document the findings in `docs/`.
