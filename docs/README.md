# ladder Documentation

Welcome to the **ladder** documentation—a universal, OS-agnostic interface for communicating with and inspecting industrial PLCs from both developer tooling and AI agents (CLI + MCP).

## Documentation Index

| Document | Description |
| :--- | :--- |
| [Architecture](architecture.md) | Layered system design (`core`, `drivers`, `web`, `cli`, `mcp_server`) and guide for adding new PLC drivers |
| [OpenPLC / Modbus TCP & RTU](openplc-modbus.md) | Hardware-agnostic Modbus TCP/RTU driver, OpenPLC `%QX`/`%IX`/`%MW` mapping, and ST export |
| [Setup & USB Drivers](setup-and-drivers.md) | Python/`uv` setup and OS-specific USB access for Windows (`WinUSB` + HVCI), Linux (`udev`), and macOS (`libusb`) |
| [Omron USB & FINS Protocol](protocol-omron-usb-fins.md) | Verified USB descriptors, ZLP handling, Toolbus `0xAB` framing, FINS commands, and live hex traces |
| [Omron CP1E UM & Ladder Format](omron-cp1e-um-format.md) | FINS `03 06` User Memory (UM) dump structure, compiled 32-bit instruction layout, and CIO bit decoding |
| [Omron CP1E-E20SDR-A Hardware Profile](omron-cp1e-e20sdr-a.md) | Hardware specs, CP1E-E20 memory map, and live baseline readings |
| [Easycon FX3UE TCP Protocol](protocol-easycon-fx3ue-tcp.md) | Verified TCP `5556` framing (`0x82` request STX), W5500 socket limits, `E00`/`E01` map, and live hex traces |
| [Easycon FX3UE Program & Bytecode Format](easycon-fx3ue-program-format.md) | `E01 0x8000` parameter header, `0x805C` compiled FX3U instructions, and Smart Farming ladder breakdown |
| [Easycon FX3UE Hardware Profile](easycon-fx3ue.md) | Hardware specs, live `192.168.1.10` baseline readings, and I/O mapping |
| [Easycon FX3UE End-to-End Workflow](easycon-fx3ue-workflow.md) | Step-by-step workflow for inspecting, backing up, editing, uploading, and restoring FX3UE ladders via CLI, Python, and MCP |
| [Easycon FX3UE Panduan Edit Efisien (ID)](easycon-fx3ue-panduan-edit-efisien.md) | Panduan ringkas alur edit cepat, peta alamat aktif (`pid_v2`), dan praktik terbaik agar edit ladder berikutnya lebih efisien |
| [Easycon FX3UE Programming & Logic Reference](easycon-fx3ue-programming-manual.md) | Official V2.8 manual distilled: device ranges, supported/unsupported instructions, `RD3A`/`WR3A`, `ADPRW`, ENET `FROM`/`TO`, HSC, and fault codes |
| [CLI & MCP Server Reference](cli-and-mcp.md) | Full reference for `ladder` CLI commands, safety flags, and `ladder-mcp` agent tools |
| [Development & Testing](development-and-testing.md) | Repository layout, `pytest` suite, offline mock transport, and protocol probing workflow |
| [PLC Reverse-Engineering Guide](reverse_engineer.md) | Step-by-step agent playbook for safely reverse-engineering any newly connected PLC and adding it to `ladder` |

## Current Support Matrix

| Vendor | Family / Model | Transport | Discovery | Info / Status | Memory R/W | Ladder UM Read | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Omron** | `CP1E-E20SDR-A` (`CP1E`) | USB (`0590:005B`, Toolbus `0xAB` + FINS) | Yes | Yes (`05 01` / `06 01`) | Yes (`01 01` / `01 02`) | Read, backup & in-place UM write (`03 06` / `03 07`) | **Live-verified** |
| **Easycon** | `FX3UE` (`FX3U`) | Ethernet TCP `5556` (`0x82` FX `E00`/`E01`/`E10`/`E11`/`E7`/`E8`) | Yes (ARP + ENQ) | Yes (`D8000..` / `M8000..`) | Yes (`E00` / `E10` / `E7`/`E8`) | Read, decode, encode & live upload/restore (`E01`/`E11`) | **Live-verified (Full R/W + Ladder Upload)** |
| **OpenPLC / Modbus** | OpenPLC Runtime & generic Modbus slaves | Modbus TCP (`:502`) & RTU (Serial) | Yes (Serial + env hosts) | Yes (probe) | Yes (`COIL`, `QX`, `DI`, `IX`, `IR`, `IW`, `QW`, `MW`, `MD`, `HR`) | Visual LD IR + IEC 61131-3 ST export | **Verified (TCP loopback + mock)** |

## Roadmap

1. **Expand instruction encoder/decoder coverage:** Add full mnemonic encoding for Omron CP1E UM instructions and additional FX3U applied/positioning instructions.
2. **Additional transports & models:** Add FINS/UDP and FINS/TCP transports (`CP1L-E`, `CJ2M`), Host Link serial, and standard Modbus TCP/RTU.
3. **Additional PLC vendors:** Add drivers under `src/ladder/drivers/` implementing `PlcDriver` (e.g., Mitsubishi MELSEC SLMP, Siemens S7, Allen-Bradley EtherNet/IP).
