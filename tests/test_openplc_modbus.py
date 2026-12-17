"""Unit and local loopback tests for the OpenPLC / hardware-agnostic Modbus TCP & RTU driver."""

from __future__ import annotations

import socket
import threading
import time

import pytest
from pymodbus.datastore import ModbusDeviceContext, ModbusSequentialDataBlock, ModbusServerContext
from pymodbus.server import ServerStop, StartTcpServer

from ladder.core.driver import PlcProtocolError
from ladder.core.ladder_ir import LadderNode, LadderProgram, LadderRung
from ladder.drivers.openplc.driver import OpenPlcDriver
from ladder.drivers.openplc.ladder_codec import (
    evaluate_ladder_once,
    ladder_program_to_st,
    parse_st_or_json_to_ladder,
)
from ladder.drivers.openplc.memory_map import (
    parse_openplc_operand,
    resolve_modbus_bit_address,
    resolve_modbus_word_range,
)
from ladder.drivers.openplc.transport import InMemoryModbusBackend


def test_openplc_modbus_address_mapping() -> None:
    spec, addr, bit = resolve_modbus_bit_address("QX", 2, 3, for_write=True)
    assert spec.canonical_name == "QX"
    assert addr == 19  # 2*8 + 3
    assert bit is None

    spec, addr, bit = resolve_modbus_bit_address("MW", 10, 5, for_write=True)
    assert spec.modbus_table == "holding_register"
    assert addr == 1034  # 1024 + 10
    assert bit == 5

    spec, addr, count = resolve_modbus_word_range("MD", 4, count=2, for_write=True)
    assert addr == 2056  # 2048 + 4*2
    assert count == 4

    with pytest.raises(PlcProtocolError, match="read-only"):
        resolve_modbus_word_range("IX", 0, 1, for_write=True)

    with pytest.raises(PlcProtocolError, match="read-only"):
        resolve_modbus_bit_address("DI", 0, 0, for_write=True)

    assert parse_openplc_operand("%QX1.4") == ("QX", 1, 4)
    assert parse_openplc_operand("%MW12") == ("MW", 12, None)
    assert parse_openplc_operand("COIL:20") == ("COIL", 1, 4)
    assert parse_openplc_operand("HR:50.2") == ("HR", 50, 2)


def test_openplc_driver_in_memory_rw_and_dry_run() -> None:
    backend = InMemoryModbusBackend()
    backend.discrete_inputs[0] = True
    backend.input_registers[3] = 4321

    drv = OpenPlcDriver(transport_mode="tcp", backend=backend)
    with drv:
        info = drv.get_info()
        assert "OpenPLC" in info.model
        status = drv.get_status()
        assert status.fatal_error is False

        # Dry-run must not mutate backend
        dry = drv.write_bit("QX", 0, 2, True, dry_run=True)
        assert dry.dry_run is True
        assert backend.coils.get(2, False) is False

        # Live write + read back
        live = drv.write_bit("QX", 0, 2, True, dry_run=False)
        assert live.acknowledged is True
        assert drv.read_bit("QX", 0, 2) is True
        assert drv.read_bit("IX", 0, 0) is True
        assert drv.read_operand_bool("%QX0.2") is True

        # Holding registers: MW and MD
        drv.write_memory("MW", 5, [0x1234, 0xABCD], dry_run=False)
        mw = drv.read_memory("MW", 5, count=2)
        assert mw.values == [0x1234, 0xABCD]

        drv.write_memory("MD", 1, [0x12345678], dry_run=False)
        md = drv.read_memory("MD", 1, count=1)
        assert md.values == [0x12345678]

        # Input registers
        ir = drv.read_memory("IW", 3, count=1)
        assert ir.values == [4321]


def test_openplc_st_generation_and_evaluator() -> None:
    prog = LadderProgram(
        driver="openplc",
        program_name="pump_ctrl",
        rungs=[
            LadderRung(
                id="r0",
                index=0,
                comment="Start/Seal circuit",
                nodes=[
                    LadderNode(id="c0", kind="contact", variant="default", mnemonic="CONTACT_NO", operand="%IX0.0", branch=0),
                    LadderNode(id="c1", kind="contact", variant="default", mnemonic="CONTACT_NO", operand="%QX0.0", branch=1),
                    LadderNode(id="c2", kind="contact", variant="negated", mnemonic="CONTACT_NC", operand="%IX0.1", branch=0),
                    LadderNode(id="q0", kind="coil", variant="default", mnemonic="COIL", operand="%QX0.0"),
                ],
            )
        ],
    )
    drv = OpenPlcDriver()
    compiled = drv.compile_ladder_ir(prog)
    assert compiled.valid is True
    assert "PROGRAM PUMP_CTRL" in compiled.code
    assert "AT %IX0.0 : BOOL;" in compiled.code
    assert "AT %QX0.0 : BOOL;" in compiled.code
    assert "END_PROGRAM" in compiled.code

    st_only = ladder_program_to_st(prog)
    assert st_only == compiled.code

    # Evaluate once against in-memory backend
    backend = InMemoryModbusBackend()
    backend.discrete_inputs[0] = True
    backend.discrete_inputs[1] = False
    with OpenPlcDriver(backend=backend) as live_drv:
        states = evaluate_ladder_once(
            prog,
            read_bit_fn=live_drv.read_operand_bool,
            write_bit_fn=lambda op, val: live_drv.write_bit(
                *parse_openplc_operand(op)[:2],
                parse_openplc_operand(op)[2] or 0,
                val,
                dry_run=False,
            ),
        )
        assert states["%QX0.0"] is True
        assert live_drv.read_bit("QX", 0, 0) is True

    # JSON roundtrip via parse_st_or_json_to_ladder
    parsed_json = parse_st_or_json_to_ladder(prog.model_dump_json())
    assert len(parsed_json.rungs) == 1


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_openplc_real_modbus_tcp_loopback() -> None:
    try:
        port = _find_free_port()
    except OSError:
        pytest.skip("Loopback socket binding not permitted in this environment.")

    store = ModbusDeviceContext(
        di=ModbusSequentialDataBlock(1, [1, 0, 1, 0] + [0] * 60),
        co=ModbusSequentialDataBlock(1, [0] * 64),
        hr=ModbusSequentialDataBlock(1, [0] * 2100),
        ir=ModbusSequentialDataBlock(1, [555] + [0] * 63),
    )
    context = ModbusServerContext(devices=store, single=True)
    thread = threading.Thread(
        target=StartTcpServer,
        kwargs={"context": context, "address": ("127.0.0.1", port)},
        daemon=True,
    )
    thread.start()

    # Wait briefly until the TCP port accepts connections
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.05)

    try:
        drv = OpenPlcDriver(transport_mode="tcp", host="127.0.0.1", port=port, unit_id=1)
        with drv:
            drv.write_bit("QX", 0, 1, True, dry_run=False)
            assert drv.read_bit("QX", 0, 1) is True

            drv.write_memory("MW", 2, [777], dry_run=False)
            assert drv.read_memory("MW", 2, count=1).values == [777]
            assert drv.read_memory("IW", 0, count=1).values == [555]
    finally:
        ServerStop()
        thread.join(timeout=2.0)
