"""Tests for the Ladder localhost FastAPI web server and SPA serving."""

from __future__ import annotations

from fastapi.testclient import TestClient

from ladder.core.ladder_ir import LadderNode, LadderProgram, LadderRung
from ladder.drivers.openplc.driver import OpenPlcDriver
from ladder.drivers.openplc.transport import InMemoryModbusBackend
from ladder.web.server import SessionManager, create_app


def test_health_index_and_driver_capabilities() -> None:
    app = create_app()
    client = TestClient(app)

    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "app": "ladder"}

    index = client.get("/")
    assert index.status_code == 200
    assert "Ladder" in index.text

    drivers_res = client.get("/api/drivers")
    assert drivers_res.status_code == 200
    drivers = drivers_res.json()
    by_name = {d["driver_name"]: d for d in drivers}
    assert {"omron_cp1e", "easycon_fx3ue", "openplc"}.issubset(by_name)
    for name in ("omron_cp1e", "easycon_fx3ue", "openplc"):
        assert len(by_name[name]["instructions"]) > 0
        assert len(by_name[name]["memory_areas"]) > 0


def test_offline_ladder_compile_for_all_drivers() -> None:
    app = create_app()
    client = TestClient(app)

    # OpenPLC ST compile
    openplc_prog = {
        "driver": "openplc",
        "program_name": "main",
        "rungs": [
            {
                "id": "r0",
                "index": 0,
                "nodes": [
                    {"id": "n0", "kind": "contact", "variant": "default", "mnemonic": "CONTACT_NO", "operand": "%IX0.0"},
                    {"id": "n1", "kind": "coil", "variant": "default", "mnemonic": "COIL", "operand": "%QX0.0"},
                ],
            }
        ],
    }
    res = client.post("/api/ladder/compile", json={"driver": "openplc", "program": openplc_prog})
    assert res.status_code == 200
    data = res.json()
    assert data["valid"] is True
    assert "AT %QX0.0 : BOOL;" in data["code"]

    # Easycon FX3UE bytecode compile
    easycon_prog = {
        "driver": "easycon_fx3ue",
        "program_name": "main",
        "rungs": [
            {
                "id": "r0",
                "index": 0,
                "nodes": [
                    {"id": "n0", "kind": "contact", "variant": "default", "mnemonic": "LD", "operand": "X000"},
                    {"id": "n1", "kind": "coil", "variant": "default", "mnemonic": "OUT", "operand": "Y000"},
                ],
            }
        ],
    }
    res = client.post("/api/ladder/compile", json={"driver": "easycon_fx3ue", "program": easycon_prog})
    assert res.status_code == 200
    assert res.json()["valid"] is True
    assert res.json()["size_bytes"] > 0

    # Omron CP1E compile (valid + invalid)
    omron_prog = {
        "driver": "omron_cp1e",
        "program_name": "NewProgram1",
        "rungs": [
            {
                "id": "r0",
                "index": 0,
                "nodes": [
                    {"id": "n0", "kind": "contact", "variant": "negated", "mnemonic": "LD NOT", "operand": "CIO 0.00"},
                    {"id": "n1", "kind": "coil", "variant": "default", "mnemonic": "OUT", "operand": "CIO 100.00"},
                ],
            }
        ],
    }
    res = client.post("/api/ladder/compile", json={"driver": "omron_cp1e", "program": omron_prog})
    assert res.status_code == 200
    assert res.json()["valid"] is True

    bad_easycon = {
        "driver": "easycon_fx3ue",
        "program_name": "main",
        "rungs": [
            {"id": "r0", "index": 0, "nodes": [{"id": "n0", "kind": "contact", "mnemonic": "LD", "operand": ""}]}
        ],
    }
    bad_res = client.post("/api/ladder/compile", json={"driver": "easycon_fx3ue", "program": bad_easycon})
    assert bad_res.status_code == 200
    assert bad_res.json()["valid"] is False
    assert bad_res.json()["errors"]


def test_live_writes_refused_without_confirm_and_connected_roundtrip() -> None:
    session = SessionManager()
    backend = InMemoryModbusBackend()
    backend.discrete_inputs[0] = True
    drv = OpenPlcDriver(backend=backend)
    session.attach_driver("openplc", drv, {"transport_mode": "mock"})

    app = create_app(session_manager=session)
    client = TestClient(app)

    # Safety guards: refuse live writes when confirm=False
    r_mem = client.post(
        "/api/memory/write",
        json={"area": "MW", "address": 0, "values": [42], "dry_run": False, "confirm": False},
    )
    assert r_mem.status_code == 400
    assert "confirm=True" in r_mem.json()["detail"]

    r_bit = client.post(
        "/api/bit/write",
        json={"area": "QX", "word": 0, "bit": 1, "value": True, "dry_run": False, "confirm": False},
    )
    assert r_bit.status_code == 400
    assert "confirm=True" in r_bit.json()["detail"]

    starter = LadderProgram(
        driver="openplc",
        rungs=[
            LadderRung(
                id="r0",
                index=0,
                nodes=[
                    LadderNode(id="n0", kind="contact", mnemonic="CONTACT_NO", operand="%IX0.0"),
                    LadderNode(id="n1", kind="coil", mnemonic="COIL", operand="%QX0.1"),
                ],
            )
        ],
    ).model_dump(mode="json")
    r_up = client.post(
        "/api/ladder/upload",
        json={"driver": "openplc", "program": starter, "dry_run": False, "confirm": False},
    )
    assert r_up.status_code == 400
    assert "confirm=True" in r_up.json()["detail"]

    # Confirmed writes & readback
    ok_mem = client.post(
        "/api/memory/write",
        json={"area": "MW", "address": 3, "values": [9001], "dry_run": False, "confirm": True},
    )
    assert ok_mem.status_code == 200
    rd_mem = client.post("/api/memory/read", json={"area": "MW", "address": 3, "count": 1})
    assert rd_mem.status_code == 200
    assert rd_mem.json()["values"] == [9001]

    ok_bit = client.post(
        "/api/bit/write",
        json={"area": "QX", "word": 0, "bit": 1, "value": True, "dry_run": False, "confirm": True},
    )
    assert ok_bit.status_code == 200
    rd_bit = client.post("/api/bit/read", json={"area": "QX", "word": 0, "bit": 1})
    assert rd_bit.status_code == 200
    assert rd_bit.json()["value"] is True

    # Poll operands
    poll = client.post("/api/ladder/poll", json={"operands": ["%IX0.0", "%QX0.1", "INVALID"]})
    assert poll.status_code == 200
    assert poll.json()["connected"] is True
    assert poll.json()["states"] == {"%IX0.0": True, "%QX0.1": True}
