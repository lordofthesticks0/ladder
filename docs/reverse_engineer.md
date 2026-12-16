# Agent Guide: Reverse-Engineering a Connected PLC

This playbook describes how any AI agent (or developer) can systematically and safely reverse-engineer an unknown industrial PLC once it is physically connected, and integrate it into `openplc`.

The workflow below is modeled directly on how the **Omron CP1E-E20SDR-A** USB/FINS/UM driver was reverse-engineered and verified in this repository (see [protocol-omron-usb-fins.md](protocol-omron-usb-fins.md) and [omron-cp1e-um-format.md](omron-cp1e-um-format.md)).

---

## 0. Golden Safety Rules

Industrial PLCs control real physical machinery. Follow these rules without exception:

1. **Read-only first, always.** Never send write, force, mode-change (`STOP`/`RUN`), or memory-clear commands during initial discovery or protocol probing.
2. **Never mutate without explicit user confirmation.** Before any write, bit force, program upload, or mode switch, confirm with the user that physical outputs are safely disconnected or in a safe test state.
3. **Backup before write.** Before writing to program memory or critical registers, capture and save a full binary backup (`.bin` + metadata `.json`) under `backups/` or `captures/`.
4. **Log every wire exchange.** Save all raw hex traces, probe logs, and packet captures under `captures/` (already gitignored for `*.json`, `*.pcap`, `*.pcapng`, `*.bin`, `*.log`).
5. **Never guess undocumented opcodes or checksums on live hardware.** Verify framing, lengths, and checksums mathematically against captured traffic before sending a crafted write frame.

---

## Phase 1: Physical & OS-Level Discovery

First, determine how the PLC is connected and whether the OS allows raw access to it.

### A. USB-Connected PLCs
1. **Enumerate host USB devices** to find the Vendor ID (`VID`), Product ID (`PID`), manufacturer/product strings, and OS driver binding:
   - Reuse helpers in [src/openplc/core/host_usb.py](../src/openplc/core/host_usb.py) (`query_host_usb_devices`, `diagnose_usb_access_failure`).
   - On **Windows**, check PnP driver service and Memory Integrity (HVCI) via [src/openplc/core/pnp_windows.py](../src/openplc/core/pnp_windows.py). If the vendor driver blocks `libusb`, instruct the user to bind **WinUSB** via Zadig (keeps HVCI enabled; see [setup-and-drivers.md](setup-and-drivers.md)).
   - On **Linux**, check `lsusb -v` and `udev` permissions (`MODE="0660"`).
   - On **macOS**, check `ioreg` and `libusb` availability.
2. **Inspect USB descriptors and endpoints** (using `pyusb` / `libusb`):
   - Check `bInterfaceClass`:
     - `0x02` (CDC-ACM) or FTDI/CP210x/CH340 VID:PID -> Treat as a **Serial** port (jump to B).
     - `0xFF` (Vendor Specific) -> Direct **USB Bulk / Interrupt** transport. Record the Bulk IN (`0x8x`) and Bulk OUT (`0x0x`) endpoint addresses and `wMaxPacketSize` (commonly `64` or `512` bytes).
     - `0x03` (HID) -> HID reports over interrupt/control transfers.

### B. Serial-Connected PLCs (RS-232 / RS-485 / USB-Serial)
1. Identify the port (`COMx` on Windows, `/dev/ttyUSB*` or `/dev/ttyACM*` on Linux, `/dev/cu.*` on macOS).
2. Identify serial parameters from hardware documentation or common industrial defaults:
   - Baud rates: `9600`, `19200`, `38400`, `57600`, `115200`
   - Framing: `8N1`, `8E1`, `7E2`, `7E1`

### C. Ethernet-Connected PLCs (TCP / UDP)
1. Confirm network reachability (`ping`, ARP table, subnet mask).
2. Check standard industrial protocol ports (read-only TCP connect / port check):
   - `502/tcp` — Modbus TCP
   - `102/tcp` — Siemens S7 (ISO-on-TCP / COTP)
   - `44818/tcp`, `2222/udp` — EtherNet/IP (CIP / Allen-Bradley)
   - `9600/udp`, `9600/tcp` — Omron FINS
   - `5006/udp`, `5007/tcp` — Mitsubishi MELSEC / SLMP
   - `4840/tcp` — OPC UA

---

## Phase 2: Transport Layer Quirks

Before blaming the protocol layer, account for low-level transport behavior:

- **USB Bulk Zero-Length Packets (ZLPs):** Many PLCs (including Omron CP1E) emit `0`-byte packets on Bulk IN before sending the real payload. Your transport `exchange()` loop must ignore empty `b""` reads until the timeout expires, rather than returning early.
- **Stale IN-Pipe Desync:** If a previous read timed out or aborted, unread bytes may sit in the PLC's IN FIFO and shift every subsequent response by one command. Drain the IN endpoint on `open()` until a genuine timeout occurs.
- **Multi-Packet Reassembly:** Responses larger than `wMaxPacketSize` (e.g., > 64 bytes on USB 1.1/2.0 Full Speed) arrive across multiple `read()` calls. Parse the frame header length field as soon as the first packet arrives and keep reading until the full declared frame is received.
- **Session Handshakes (Ethernet/TCP):** Protocols like S7 (COTP CR/CC + S7 Setup Communication), EtherNet/IP (`RegisterSession`), and FINS/TCP (node address handshake) require a session-open exchange before any read command will succeed.

---

## Phase 3: Protocol & Framing Discovery

There are two complementary ways to uncover the wire format. Always prefer **Passive Capture** first if the vendor's programming software is available.

### Approach A: Passive Traffic Capture (Fastest & Safest)
1. Capture traffic while the official vendor IDE performs one action at a time:
   - **USB:** Wireshark + USBPcap (Windows) or `usbmon` (Linux).
   - **Ethernet:** Wireshark / `tshark` / `tcpdump`.
   - **Serial:** Port monitor / loopback tap.
2. Save captures to `captures/<vendor>-<action>.pcapng` and isolate minimal, single-action exchanges:
   - Connect / Handshake
   - Read CPU Info (model & firmware)
   - Read CPU Status (`RUN` / `STOP` / errors)
   - Read 1–4 words of a known memory area
   - Upload / Read program memory
3. Annotate each TX/RX pair in hex and separate the **outer transport framing** (magic byte, length, checksum/CRC) from the **inner application protocol** (header, command code, address, payload, status/end code).

### Approach B: Active Read-Only Probing (No Vendor IDE Available)
1. Identify the most likely protocol family from the vendor and transport (e.g., Modbus RTU/TCP, FINS, Host Link, SLMP/MC, S7, CIP, vendor ASCII/binary).
2. Build a **strictly read-only probe script** (under `tools/` or a driver module, modeled on `src/openplc/drivers/omron/usb_framing.py`) that sends only harmless identification or status commands across candidate wrappers:
   - Raw protocol frame
   - Length-prefixed frames (1B, 2B BE/LE, 4B BE/LE)
   - Magic-byte + length + checksum variants (`sum8`, `sum16` BE/LE, XOR/FCS, CRC-16 Modbus/CCITT)
   - ASCII frames (`@...\r`, `STX ... ETX`, etc.)
3. Record every attempt (`name`, `request_hex`, `response_hex`, `elapsed_ms`, `error`) to `captures/probe-<timestamp>.json`.
4. **Analyze any non-empty reply:**
   - Look for echoed sequence/transaction IDs (`SID`, `TID`).
   - Look for ASCII substrings (model number, firmware version, unit name).
   - Verify the length field relationship (`payload_len` vs `payload_len + checksum_len` vs `total_len`).
   - Verify the checksum over every plausible slice (with/without magic byte, with/without length bytes).

---

## Phase 4: Mapping Identity, Status & Memory Areas

Once a reliable read-only round trip works:

1. **Controller Identity (`get_info`):**
   - Decode model name, series, firmware version, and hardware capabilities.
2. **Controller Status (`get_status`):**
   - Decode operating mode (`RUN`, `MONITOR`, `PROGRAM`/`STOP`) and fatal/non-fatal error flags.
3. **Memory Map (`read_memory` / `read_bit`):**
   - Test read-only queries against each documented memory area (inputs, outputs, internal bits, holding/data registers, timers, counters).
   - Determine:
     - Area codes (separate word vs. bit codes, or unified).
     - Byte order (big-endian vs. little-endian 16-bit/32-bit words).
     - Bit numbering (`0..15` vs. octal `0..7`, low-byte vs. high-byte mapping).
     - Valid address bounds and exact error codes returned when reading out of range.
   - Cross-check live values (e.g., toggle a physical input switch or inspect a known register) to confirm address and bit mapping.

---

## Phase 5: Reverse-Engineering Program / Ladder Memory & Upload (Core Requirement)

Reading, decoding, backing up, and uploading ladder/user programs is a **core feature** of `openplc`. Every target PLC driver **must** complete this phase unless the hardware/firmware genuinely does not expose program memory over the available interface (in which case, document that hardware limitation explicitly in `docs/`).

1. **Read the full program area in chunks (read-only):**
   - Loop from `offset = 0` with a safe chunk size (e.g., `128` or `256` bytes) until the end-of-program marker or final chunk flag is reached.
   - Watch for hardware quirks on the final chunk (e.g., Omron CP1E returns error code `0x1104` *alongside* valid trailing bytes and bit `15` set in `size_word`).
   - Save the complete raw dump to `backups/` with a SHA-256 hash and metadata.
2. **Inspect container structure:**
   - Look for word alignment (16-bit vs. 32-bit), magic markers, total length fields, task/section tables, ASCII program names, and header/trailer checksums.
3. **Use differential analysis to decode instructions & checksums:**
   - Make **one tiny, controlled change** in the vendor IDE (or compare two known minimal programs):
     - Change a contact from NO (`LD`) to NC (`LD NOT`).
     - Change bit `0.00` to `0.01`, then to `0.08`, then to channel `1.00`.
     - Add a single instruction (`AND`, `OR`, `OUT`, `TIM`, `MOV`).
   - Dump the program memory after each single change and diff the binaries word-by-word.
   - Every diff reveals:
     - Which bytes encode the opcode vs. operand vs. polarity/modifier bits.
     - How the container checksum changes, allowing you to derive and verify the exact checksum formula.
4. **Implement & Verify Safe Ladder Upload / Restore (With Explicit User Approval):**
   - Never jump straight to writing modified bytecode. Follow this exact sequence to prove end-to-end ladder upload capability:
     1. Save a verified backup (`.bin` + `.json` sidecar).
     2. Test a **no-op restore** (switch to `PROGRAM`/`STOP`, write the exact unchanged backup bytes back, return to `RUN`, confirm zero errors and identical read-back).
     3. Test a **single minimal ladder edit** (e.g., invert one contact or add one simple rung), recompute the verified checksum, upload it, switch to `RUN`, and verify zero faults and expected runtime I/O behavior.
     4. Restore the original backup when verification is complete.

---

## Phase 6: Integrating the New PLC into `openplc`

Once the protocol is verified on hardware, turn your findings into a clean, tested driver:

1. **Create a driver package** under `src/openplc/drivers/<vendor>/`:
   - `transport.py` — Implement `PlcTransport` (USB, serial, TCP, or UDP) with clean open/close/exchange and timeout handling.
   - `protocol.py` (or `framing.py` + codec) — Pure-Python frame encoders, decoders, checksums, and error-code tables (zero hardware/OS dependencies).
   - `memory_map.py` — Valid memory areas, address bounds, and validation helpers.
   - `um.py` (or `program.py`) — Program/ladder bytecode container parser, decoder, checksum calculator, and encoder for ladder uploads.
   - `<model>.py` — Implement `PlcDriver` (`name`, `vendor`, `supported_models`, `discover`, `connect`, `disconnect`, `get_info`, `get_status`, `read_memory`, `write_memory`, `read_bit`, `write_bit`, `raw_exchange`) plus ladder read/backup/upload methods, and decorate it with `@registry.register`.
2. **Register the driver:**
   - Import the new vendor package in [src/openplc/drivers/\_\_init\_\_.py](../src/openplc/drivers/__init__.py) so `openplc discover` and `discover_plcs` automatically include it.
3. **Add offline unit tests** under `tests/`:
   - Add real-capture hex regression vectors (TX/RX pairs from your `captures/` logs) to test framing, checksums, and response parsing.
   - Implement an in-memory mock `PlcTransport` (see [tests/test_cp1e_driver.py](../tests/test_cp1e_driver.py)) to test the full driver offline.
   - Run `uv run pytest -v` and ensure all tests pass without hardware attached.
4. **Expose CLI & MCP interfaces:**
   - Add CLI subcommands in [src/openplc/cli.py](../src/openplc/cli.py) (dry-run by default on writes; require `--yes` for live writes).
   - Add MCP tools in [src/openplc/mcp_server.py](../src/openplc/mcp_server.py) (require `confirm=True` for any mutating operation).
5. **Document your findings:**
   - Add a protocol reference (`docs/protocol-<vendor>-<transport>.md`) and hardware profile (`docs/<vendor>-<model>.md`) with real verified hex traces, hardware quirks, and a "Verified vs. Open Questions" table.
   - Update the support matrix in [docs/README.md](README.md).

---

## Quick Checklist for Agents

- [ ] Identified transport (USB VID:PID & endpoints / Serial port & baud / Ethernet IP & port)
- [ ] Confirmed OS-level access (WinUSB/udev/libusb/socket) without errors
- [ ] Captured or probed a **read-only** identity/status exchange and saved raw hex to `captures/`
- [ ] Verified outer framing (magic, length, checksum/CRC) and transport quirks (ZLPs, draining, multi-packet reads)
- [ ] Decoded `get_info`, `get_status`, and at least one `read_memory` area with live verification
- [ ] Dumped full program/ladder memory (`.bin` backup), decoded container/checksum/instructions, and verified safe no-op restore + minimal ladder upload (or explicitly documented hardware impossibility)
- [ ] Built pure-Python codec + program/ladder parser/encoder + `PlcTransport` + `@registry.register` `PlcDriver`
- [ ] Added offline `pytest` tests using real captured hex vectors
- [ ] Enforced `--yes` (CLI) and `confirm=True` (MCP) safety guards on all write operations
- [ ] Documented verified traces and open questions in `docs/`
