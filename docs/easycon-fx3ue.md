# Easycon FX3UE Hardware Profile

## Hardware Summary

- **Manufacturer:** Easycon (FX3UE series Ethernet PLC, Mitsubishi FX3U-compatible)
- **CPU / Core:** ARM Cortex-M4 with external **WIZnet W5500** (`D8413 = 4`) Ethernet controller
- **CPU ID (`D8001`):** `24319` (`0x5EFF`, FX3U V3.19)
- **Program Capacity (`D8002` / `D8069`):** `32,000` steps
- **Host Interface:** 10/100Base-T Ethernet (`192.168.1.10`, MAC `E0:01:4C:01:98:20`, MELSOFT TCP port `5556`)
- **I/O & Peripherals Used by Live Application:**
  - High-speed flow pulse input on `X000` (`C235`), float switch on `X002`, emergency stop on `X004`
  - Outputs `Y000..Y010` (AB Mix, Grow Light, pH Up/Down, Water Valve, Soil Pots 1–3, Soil Pump)
  - Analog expansion (`RD3A` channels `K0..K7`, `WR3A K0`)
  - `RS485-1` (`D8400 = 0x3071`) & `RS485-2` (`D8420 = 0x3081`) Modbus RTU Master (`ADPRW`)

## Detailed Protocol & Format Specs

- **TCP 5556 Protocol, `0x82` Quirk & Memory Map:** [protocol-easycon-fx3ue-tcp.md](protocol-easycon-fx3ue-tcp.md)
- **Program Header (`0x8000`) & Compiled Bytecode (`0x805C`):** [easycon-fx3ue-program-format.md](easycon-fx3ue-program-format.md)
- **End-to-End Safe Edit, Upload & Restore Workflow:** [easycon-fx3ue-workflow.md](easycon-fx3ue-workflow.md)
- **Programming & Logic Reference (Manual V2.8):** [easycon-fx3ue-programming-manual.md](easycon-fx3ue-programming-manual.md)

## Live Baseline Readings Observed (`192.168.1.10`)

- `uv run openplc easycon info --host 192.168.1.10`: `model="FX3UE"`, `firmware_version="3.19"`, `program_capacity_steps=32000`, `ip_address="192.168.1.10"`, `mac_address="E0:01:4C:01:98:20"`, `scan_time_ms={"current": 1.0, "min": 1.0, "max": 1.0}`
- `uv run openplc easycon status --host 192.168.1.10`: `mode="run"`, `fatal_error=false`, `non_fatal_error=true`, `error_code=6399` (`M8063=ON`, `D8063=6399`, `D8418=911`)
- `uv run openplc easycon read D 800 --count 1`: `2731` (`0x0AAB`, pH raw ADC -> `D840/D841` float `6.0126`)
- `uv run openplc easycon read C32 235 --count 1`: live pulse count matching `D1100`
- `uv run openplc easycon ladder --host 192.168.1.10`: `1238` steps (`2476` bytes, `287` instructions, `unknown=0`)
