"""MCP server exposing universal PLC discovery and Omron CP1E tools for AI agents."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

import ladder.drivers  # noqa: F401 - ensures built-in drivers register
from ladder.core.driver import PlcDriverError
from ladder.core.models import PlcMode
from ladder.core.registry import registry
from ladder.drivers.easycon.fx3ue import EasyconFX3UEDriver
from ladder.drivers.easycon.transport import DEFAULT_EASYCON_HOST, DEFAULT_EASYCON_PORT
from ladder.drivers.omron.cp1e import OmronCP1EDriver
from ladder.drivers.omron.usb_transport import OMRON_CP1E_PID, OMRON_VID, inspect_usb_device
from ladder.drivers.openplc.driver import (
    DEFAULT_MODBUS_HOST,
    DEFAULT_MODBUS_TCP_PORT,
    OpenPlcDriver,
)
from ladder.core.ladder_ir import LadderProgram

mcp = MCPServer("ladder")


@mcp.tool()
def discover_plcs() -> list[dict[str, Any]]:
    """Discover connected PLCs across registered drivers and return readiness diagnostics."""
    return [d.model_dump(mode="json") for d in registry.discover_all()]


@mcp.tool()
def omron_inspect_usb(vid: int = OMRON_VID, pid: int = OMRON_CP1E_PID) -> dict[str, Any]:
    """Inspect USB descriptors, endpoints, and WinUSB/libusb accessibility for an Omron PLC."""
    return inspect_usb_device(vid=vid, pid=pid).model_dump(mode="json")


@mcp.tool()
def omron_get_info() -> dict[str, Any]:
    """Read Omron CP1E controller model and firmware version via FINS 05 01."""
    with OmronCP1EDriver() as plc:
        return plc.get_info().model_dump(mode="json")


@mcp.tool()
def omron_get_status() -> dict[str, Any]:
    """Read Omron CP1E operating mode (RUN/MONITOR/PROGRAM) and error flags via FINS 06 01."""
    with OmronCP1EDriver() as plc:
        return plc.get_status().model_dump(mode="json")


@mcp.tool()
def omron_read_ladder() -> dict[str, Any]:
    """Read and inspect the current ladder program from Omron CP1E User Memory via FINS 03 06."""
    with OmronCP1EDriver() as plc:
        return plc.read_ladder().model_dump(mode="json")


@mcp.tool()
def omron_backup_um(path: str) -> dict[str, Any]:
    """Back up Omron CP1E User Memory (.bin + .json sidecar) to the given file path."""
    with OmronCP1EDriver() as plc:
        return plc.backup_um(Path(path))


@mcp.tool()
def omron_restore_um(path: str, confirm: bool = False) -> dict[str, Any]:
    """Restore a backed-up UM image (.bin) to the Omron CP1E. Refuses live writes unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live PLC UM restore without confirm=True. "
            "Set confirm=True explicitly after verifying the backup path."
        )
    with OmronCP1EDriver() as plc:
        return plc.restore_um(Path(path), resume_mode=PlcMode.RUN).model_dump(mode="json")


@mcp.tool()
def omron_read_memory(area: str, address: int, count: int = 1) -> dict[str, Any]:
    """Read one or more 16-bit words from an Omron CP1E memory area (CIO, DM, WR, HR, AR, TIM, CNT)."""
    with OmronCP1EDriver() as plc:
        return plc.read_memory(area=area, address=address, count=count).model_dump(mode="json")


@mcp.tool()
def omron_write_memory(
    area: str,
    address: int,
    values: list[int],
    confirm: bool = False,
) -> dict[str, Any]:
    """Write 16-bit words to an Omron CP1E memory area. Refuses live writes unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live PLC memory write without confirm=True. "
            "Set confirm=True explicitly after verifying target area and values."
        )
    with OmronCP1EDriver() as plc:
        return plc.write_memory(area=area, address=address, values=values, dry_run=False).model_dump(
            mode="json"
        )


@mcp.tool()
def omron_read_bit(area: str, word: int, bit: int) -> dict[str, Any]:
    """Read a single boolean bit (0..15) from an Omron CP1E bit-addressable area."""
    with OmronCP1EDriver() as plc:
        state = plc.read_bit(area=area, word=word, bit=bit)
    return {"area": area.upper(), "word": word, "bit": bit, "value": state}


@mcp.tool()
def omron_write_bit(
    area: str,
    word: int,
    bit: int,
    value: bool,
    confirm: bool = False,
) -> dict[str, Any]:
    """Write a single boolean bit (0..15) in an Omron CP1E. Refuses live writes unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live PLC bit write without confirm=True. "
            "Set confirm=True explicitly after verifying target bit and safety."
        )
    with OmronCP1EDriver() as plc:
        return plc.write_bit(area=area, word=word, bit=bit, value=value, dry_run=False).model_dump(
            mode="json"
        )


@mcp.tool()
def easycon_get_info(
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
) -> dict[str, Any]:
    """Read Easycon FX3UE controller model, firmware, RTC, IP, and MAC via TCP 5556 (E00)."""
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.get_info().model_dump(mode="json")


@mcp.tool()
def easycon_get_status(
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
) -> dict[str, Any]:
    """Read Easycon FX3UE operating mode (RUN/PROGRAM) and fault flags (M8000../D8061..)."""
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.get_status().model_dump(mode="json")


@mcp.tool()
def easycon_read_memory(
    area: str,
    address: int,
    count: int = 1,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
) -> dict[str, Any]:
    """Read registers or bit-packed words from an Easycon FX3UE area (D, SD, T, C, C32, M, SM, X, Y, S, CC)."""
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.read_memory(area=area, address=address, count=count).model_dump(mode="json")


@mcp.tool()
def easycon_read_bit(
    area: str,
    word: int,
    bit: int,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
) -> dict[str, Any]:
    """Read a single boolean bit (0..15) from an Easycon FX3UE bit-addressable area (M, SM, X, Y, S, CC)."""
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        state = plc.read_bit(area=area, word=word, bit=bit)
    return {"area": area.upper(), "word": word, "bit": bit, "value": state}


@mcp.tool()
def easycon_read_ladder(
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
) -> dict[str, Any]:
    """Read and decode the compiled ladder program from an Easycon FX3UE PLC (E01 0x805C)."""
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.read_ladder().model_dump(mode="json")


@mcp.tool()
def easycon_backup_program(
    path: str,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
) -> dict[str, Any]:
    """Back up Easycon FX3UE compiled ladder (.bin + .json sidecar) read-only."""
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.backup_program(Path(path))


@mcp.tool()
def easycon_write_memory(
    area: str,
    address: int,
    values: list[int],
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Write registers to an Easycon FX3UE memory area. Refuses live writes unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live Easycon PLC memory write without confirm=True. "
            "Set confirm=True explicitly after verifying target area and values."
        )
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.write_memory(area=area, address=address, values=values, dry_run=False).model_dump(
            mode="json"
        )


@mcp.tool()
def easycon_write_bit(
    area: str,
    word: int,
    bit: int,
    value: bool,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Write a single boolean bit (0..15) in an Easycon FX3UE area. Refuses live writes unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live Easycon PLC bit write without confirm=True. "
            "Set confirm=True explicitly after verifying target bit and safety."
        )
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.write_bit(area=area, word=word, bit=bit, value=value, dry_run=False).model_dump(
            mode="json"
        )


@mcp.tool()
def easycon_force_coil(
    device: str,
    value: bool,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Force an Easycon FX3UE bit device ON (E7) or OFF (E8). Refuses live force unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live Easycon PLC coil force without confirm=True. "
            "Set confirm=True explicitly after verifying target device and safety."
        )
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.force_coil(device=device, value=value, dry_run=False).model_dump(mode="json")


@mcp.tool()
def easycon_stop(
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Switch an Easycon FX3UE PLC to STOP mode (M8037 ON). Refuses unless confirm=True."""
    if not confirm:
        raise PlcDriverError("Refusing live Easycon PLC STOP without confirm=True.")
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.stop().model_dump(mode="json")


@mcp.tool()
def easycon_run(
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Switch an Easycon FX3UE PLC to RUN mode (M8037 OFF + M8035/M8036 ON). Refuses unless confirm=True."""
    if not confirm:
        raise PlcDriverError("Refusing live Easycon PLC RUN without confirm=True.")
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.run().model_dump(mode="json")


@mcp.tool()
def easycon_restore_program(
    path: str,
    resume_run: bool = True,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Restore a backed-up .bin FX3U ladder program to an Easycon FX3UE PLC. Refuses unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live Easycon PLC ladder restore without confirm=True. "
            "Verify physical outputs are safe and pass confirm=True explicitly."
        )
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.restore_program(Path(path), resume_run=resume_run).model_dump(mode="json")


@mcp.tool()
def easycon_upload_ladder(
    instructions: list[str],
    resume_run: bool = True,
    host: str = DEFAULT_EASYCON_HOST,
    port: int = DEFAULT_EASYCON_PORT,
    confirm: bool = False,
) -> dict[str, Any]:
    """Compile FX3U mnemonic instructions and upload them to an Easycon FX3UE PLC. Refuses unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live Easycon PLC ladder upload without confirm=True. "
            "Back up the current program first and set confirm=True explicitly."
        )
    with EasyconFX3UEDriver(host=host, port=port) as plc:
        return plc.upload_ladder(instructions, resume_run=resume_run, dry_run=False)


def _openplc_driver(
    transport_mode: str = "tcp",
    host: str = DEFAULT_MODBUS_HOST,
    port: int = DEFAULT_MODBUS_TCP_PORT,
    serial_port: str = "",
    baudrate: int = 9600,
    unit_id: int = 1,
) -> OpenPlcDriver:
    return OpenPlcDriver(
        transport_mode=transport_mode,  # type: ignore[arg-type]
        host=host,
        port=port,
        serial_port=serial_port,
        baudrate=baudrate,
        unit_id=unit_id,
    )


@mcp.tool()
def openplc_get_info(
    transport_mode: str = "tcp",
    host: str = DEFAULT_MODBUS_HOST,
    port: int = DEFAULT_MODBUS_TCP_PORT,
    serial_port: str = "",
    baudrate: int = 9600,
    unit_id: int = 1,
) -> dict[str, Any]:
    """Connect and read OpenPLC / Modbus TCP or RTU target metadata."""
    with _openplc_driver(transport_mode, host, port, serial_port, baudrate, unit_id) as plc:
        return plc.get_info().model_dump(mode="json")


@mcp.tool()
def openplc_read_memory(
    area: str,
    address: int,
    count: int = 1,
    transport_mode: str = "tcp",
    host: str = DEFAULT_MODBUS_HOST,
    port: int = DEFAULT_MODBUS_TCP_PORT,
    serial_port: str = "",
    baudrate: int = 9600,
    unit_id: int = 1,
) -> dict[str, Any]:
    """Read registers/coils from an OpenPLC / Modbus target (COIL, QX, DI, IX, IR, IW, QW, MW, MD, HR)."""
    with _openplc_driver(transport_mode, host, port, serial_port, baudrate, unit_id) as plc:
        return plc.read_memory(area=area, address=address, count=count).model_dump(mode="json")


@mcp.tool()
def openplc_write_memory(
    area: str,
    address: int,
    values: list[int],
    transport_mode: str = "tcp",
    host: str = DEFAULT_MODBUS_HOST,
    port: int = DEFAULT_MODBUS_TCP_PORT,
    serial_port: str = "",
    baudrate: int = 9600,
    unit_id: int = 1,
    confirm: bool = False,
) -> dict[str, Any]:
    """Write registers/coils to an OpenPLC / Modbus target. Refuses live writes unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live OpenPLC/Modbus memory write without confirm=True. "
            "Set confirm=True explicitly after verifying target area and values."
        )
    with _openplc_driver(transport_mode, host, port, serial_port, baudrate, unit_id) as plc:
        return plc.write_memory(area=area, address=address, values=values, dry_run=False).model_dump(
            mode="json"
        )


@mcp.tool()
def openplc_read_bit(
    area: str,
    word: int,
    bit: int,
    transport_mode: str = "tcp",
    host: str = DEFAULT_MODBUS_HOST,
    port: int = DEFAULT_MODBUS_TCP_PORT,
    serial_port: str = "",
    baudrate: int = 9600,
    unit_id: int = 1,
) -> dict[str, Any]:
    """Read a single boolean bit from an OpenPLC / Modbus bit or register area."""
    with _openplc_driver(transport_mode, host, port, serial_port, baudrate, unit_id) as plc:
        state = plc.read_bit(area=area, word=word, bit=bit)
    return {"area": area.upper(), "word": word, "bit": bit, "value": state}


@mcp.tool()
def openplc_write_bit(
    area: str,
    word: int,
    bit: int,
    value: bool,
    transport_mode: str = "tcp",
    host: str = DEFAULT_MODBUS_HOST,
    port: int = DEFAULT_MODBUS_TCP_PORT,
    serial_port: str = "",
    baudrate: int = 9600,
    unit_id: int = 1,
    confirm: bool = False,
) -> dict[str, Any]:
    """Write a single boolean bit on an OpenPLC / Modbus target. Refuses unless confirm=True."""
    if not confirm:
        raise PlcDriverError(
            "Refusing live OpenPLC/Modbus bit write without confirm=True. "
            "Set confirm=True explicitly after verifying target bit and safety."
        )
    with _openplc_driver(transport_mode, host, port, serial_port, baudrate, unit_id) as plc:
        return plc.write_bit(area=area, word=word, bit=bit, value=value, dry_run=False).model_dump(
            mode="json"
        )


@mcp.tool()
def openplc_compile_ladder_st(program: dict[str, Any]) -> dict[str, Any]:
    """Compile a LadderProgram IR JSON object into OpenPLC IEC 61131-3 Structured Text."""
    parsed = LadderProgram.model_validate(program)
    return OpenPlcDriver().compile_ladder_ir(parsed).model_dump(mode="json")


def main() -> None:
    """Run the ladder MCP stdio server."""
    mcp.run()


if __name__ == "__main__":
    main()
