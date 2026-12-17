# OpenPLC / Hardware-Agnostic Modbus (TCP & RTU) Driver

The `openplc` driver (`src/ladder/drivers/openplc/`) provides hardware-agnostic communication over **Modbus TCP** and **Modbus RTU** (serial/RS-485), supporting both OpenPLC Runtime IEC 61131-3 register conventions and direct raw Modbus addressing for any Modbus-capable PLC, microcontroller, HMI, or VFD.

## Address Mapping

| Area | Aliases | Modbus Table | Function Codes | Addressing | Writable |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `QX` | `%QX` | Coils | FC 01 / 05 / 15 | `%QX<byte>.<bit>` -> coil `byte * 8 + bit` | Yes |
| `COIL` | `COILS`, `0X` | Coils | FC 01 / 05 / 15 | Direct coil index `0..65535` | Yes |
| `IX` | `%IX` | Discrete Inputs | FC 02 | `%IX<byte>.<bit>` -> input `byte * 8 + bit` | No |
| `DI` | `1X` | Discrete Inputs | FC 02 | Direct discrete input `0..65535` | No |
| `IW` | `%IW` | Input Registers | FC 04 | `%IW<n>` -> input register `n` (`0..1023`) | No |
| `IR` | `3X` | Input Registers | FC 04 | Direct input register `0..65535` | No |
| `QW` | `%QW` | Holding Registers | FC 03 / 06 / 16 | `%QW<n>` -> holding register `0..1023` | Yes |
| `MW` | `%MW` | Holding Registers | FC 03 / 06 / 16 | `%MW<n>` -> holding register `1024 + n` | Yes |
| `MD` | `%MD` | Holding Registers | FC 03 / 16 | `%MD<n>` -> 32-bit dword at `2048 + 2*n` | Yes |
| `HR` | `4X`, `HOLDING` | Holding Registers | FC 03 / 06 / 16 | Direct holding register `0..65535` | Yes |

## CLI Usage

```bash
# TCP (default 127.0.0.1:502, unit 1)
uv run ladder openplc info --host 127.0.0.1 --port 502
uv run ladder openplc status --host 127.0.0.1 --port 502
uv run ladder openplc read MW 0 --count 4
uv run ladder openplc write MW 0 42 --yes
uv run ladder openplc read-bit QX 0 0
uv run ladder openplc write-bit QX 0 0 1 --yes

# RTU (Serial / RS-485)
uv run ladder openplc read HR 10 --transport rtu --serial-port /dev/ttyUSB0 --baudrate 9600 --unit-id 1

# Export visual Ladder JSON to OpenPLC IEC 61131-3 Structured Text (.st)
uv run ladder openplc export-st my_program.ladder.json --out main.st
```

## Ladder Compilation & Visual IDE

In the localhost IDE (`uv run ladder ui`), selecting **OpenPLC / Modbus (TCP & RTU)** loads the OpenPLC instruction palette (`CONTACT_NO`, `CONTACT_NC`, `CONTACT_P`, `CONTACT_N`, `COIL`, `COIL_N`, `COIL_SET`, `COIL_RESET`, `TON`, `TOF`, `CTU`, `CTD`, `MOV`, `ADD`, `SUB`, `GT`, `LT`, `EQ`). Compiling generates IEC 61131-3 Structured Text (`PROGRAM ... VAR ... AT %IX/%QX/%MW ... END_PROGRAM`) ready for OpenPLC Runtime, while live mode polls and writes Modbus coils and registers in real time.
