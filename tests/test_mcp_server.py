"""Tests for the ladder FastMCP server registration and safety guards."""

import asyncio

import pytest

from ladder.core.driver import PlcDriverError
from ladder.mcp_server import (
    easycon_force_coil,
    easycon_restore_program,
    easycon_run,
    easycon_stop,
    easycon_upload_ladder,
    easycon_write_bit,
    easycon_write_memory,
    mcp,
    omron_restore_um,
    omron_write_bit,
    omron_write_memory,
    openplc_write_bit,
    openplc_write_memory,
)


def test_mcp_server_registers_expected_tools() -> None:
    tools = asyncio.run(mcp.list_tools())
    names = {tool.name for tool in tools}
    expected = {
        "discover_plcs",
        "omron_inspect_usb",
        "omron_get_info",
        "omron_get_status",
        "omron_backup_um",
        "omron_read_ladder",
        "omron_read_memory",
        "omron_restore_um",
        "omron_write_memory",
        "omron_read_bit",
        "omron_write_bit",
        "easycon_get_info",
        "easycon_get_status",
        "easycon_read_memory",
        "easycon_read_bit",
        "easycon_read_ladder",
        "easycon_backup_program",
        "easycon_write_memory",
        "easycon_write_bit",
        "easycon_force_coil",
        "easycon_stop",
        "easycon_run",
        "easycon_restore_program",
        "easycon_upload_ladder",
        "openplc_get_info",
        "openplc_read_memory",
        "openplc_write_memory",
        "openplc_read_bit",
        "openplc_write_bit",
        "openplc_compile_ladder_st",
    }
    assert expected.issubset(names)


def test_mcp_write_tools_require_explicit_confirm() -> None:
    with pytest.raises(PlcDriverError, match="confirm=True"):
        omron_write_memory("DM", 0, [1], confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        omron_write_bit("CIO", 100, 0, True, confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        omron_restore_um("backups/cp1e_original.bin", confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_write_memory("D", 0, [1], confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_write_bit("M", 0, 0, True, confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_force_coil("M1534", True, confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_stop(confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_run(confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_restore_program("captures/easycon_fx3ue_backup_baseline.bin", confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        easycon_upload_ladder(["LD M1534", "OUT M1535", "END"], confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        openplc_write_memory("MW", 0, [1], confirm=False)

    with pytest.raises(PlcDriverError, match="confirm=True"):
        openplc_write_bit("QX", 0, 0, True, confirm=False)
