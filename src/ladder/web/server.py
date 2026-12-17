"""FastAPI localhost server exposing driver capabilities, PLC R/W, and visual Ladder IDE API."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import ladder.drivers  # noqa: F401 - ensures built-in drivers register
from ladder.core.driver import PlcDriver, PlcDriverError
from ladder.core.ladder_ir import LadderNode, LadderProgram, LadderRung
from ladder.core.registry import registry
from ladder.drivers.easycon.fx3ue import EasyconFX3UEDriver
from ladder.drivers.easycon.transport import DEFAULT_EASYCON_HOST, DEFAULT_EASYCON_PORT
from ladder.drivers.omron.cp1e import OmronCP1EDriver
from ladder.drivers.omron.um import parse_cio_bit_operand
from ladder.drivers.openplc.driver import (
    DEFAULT_MODBUS_HOST,
    DEFAULT_MODBUS_TCP_PORT,
    OpenPlcDriver,
    default_starter_ladder,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ConnectRequest(BaseModel):
    driver: str
    params: dict[str, Any] = Field(default_factory=dict)


class MemoryReadRequest(BaseModel):
    area: str
    address: int
    count: int = 1


class MemoryWriteRequest(BaseModel):
    area: str
    address: int
    values: list[int]
    dry_run: bool = False
    confirm: bool = False


class BitReadRequest(BaseModel):
    area: str
    word: int
    bit: int


class BitWriteRequest(BaseModel):
    area: str
    word: int
    bit: int
    value: bool
    dry_run: bool = False
    confirm: bool = False


class LadderCompileRequest(BaseModel):
    driver: str
    program: LadderProgram


class LadderUploadRequest(BaseModel):
    driver: str
    program: LadderProgram
    dry_run: bool = True
    confirm: bool = False


class LadderPollRequest(BaseModel):
    operands: list[str] = Field(default_factory=list)


def _starter_program_for_driver(driver_name: str) -> LadderProgram:
    if driver_name == "openplc":
        return default_starter_ladder()
    if driver_name == "omron_cp1e":
        return LadderProgram(
            driver="omron_cp1e",
            program_name="NewProgram1",
            rungs=[
                LadderRung(
                    id="rung-0",
                    index=0,
                    comment="Starter rung: CIO 0.00 -> CIO 100.00",
                    nodes=[
                        LadderNode(
                            id="cp1e-0-0",
                            kind="contact",
                            variant="default",
                            mnemonic="LD",
                            operand="CIO 0.00",
                        ),
                        LadderNode(
                            id="cp1e-0-1",
                            kind="coil",
                            variant="default",
                            mnemonic="OUT",
                            operand="CIO 100.00",
                        ),
                    ],
                )
            ],
            editable=True,
        )
    if driver_name == "easycon_fx3ue":
        return LadderProgram(
            driver="easycon_fx3ue",
            program_name="main",
            rungs=[
                LadderRung(
                    id="rung-0",
                    index=0,
                    comment="Starter rung: X000 -> Y000",
                    nodes=[
                        LadderNode(
                            id="fx3u-0-0",
                            kind="contact",
                            variant="default",
                            mnemonic="LD",
                            operand="X000",
                        ),
                        LadderNode(
                            id="fx3u-0-1",
                            kind="coil",
                            variant="default",
                            mnemonic="OUT",
                            operand="Y000",
                        ),
                    ],
                )
            ],
            editable=True,
        )
    return LadderProgram(driver=driver_name, program_name="main", rungs=[], editable=True)


def _instantiate_driver(driver_name: str, params: dict[str, Any]) -> PlcDriver:
    if driver_name == "openplc":
        mode = str(params.get("transport_mode", "tcp")).strip().lower()
        return OpenPlcDriver(
            transport_mode="rtu" if mode == "rtu" else "tcp",
            host=str(params.get("host", DEFAULT_MODBUS_HOST)),
            port=int(params.get("port", DEFAULT_MODBUS_TCP_PORT)),
            serial_port=str(params.get("serial_port", "")),
            baudrate=int(params.get("baudrate", 9600)),
            unit_id=int(params.get("unit_id", 1)),
        )
    if driver_name == "easycon_fx3ue":
        return EasyconFX3UEDriver(
            host=str(params.get("host", DEFAULT_EASYCON_HOST)),
            port=int(params.get("port", DEFAULT_EASYCON_PORT)),
        )
    if driver_name == "omron_cp1e":
        return OmronCP1EDriver()
    raise HTTPException(status_code=404, detail=f"Unknown driver '{driver_name}'.")


class SessionManager:
    """Thread-safe active PLC session holder for the localhost IDE."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.driver_name: str | None = None
        self.driver: PlcDriver | None = None
        self.params: dict[str, Any] = {}

    def status_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self.driver is not None,
                "driver": self.driver_name,
                "params": dict(self.params),
            }

    def attach_driver(
        self,
        driver_name: str,
        driver: PlcDriver,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Connect an already-instantiated PlcDriver (used by tests and custom transports)."""
        with self._lock:
            self.disconnect()
            driver.connect()
            self.driver_name = driver_name
            self.driver = driver
            self.params = dict(params or {})
            return self.status_dict()

    def connect(self, driver_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            self.disconnect()
            if driver_name == "offline":
                return self.status_dict()
            drv = _instantiate_driver(driver_name, params or {})
            drv.connect()
            self.driver_name = driver_name
            self.driver = drv
            self.params = dict(params or {})
            return self.status_dict()

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            if self.driver is not None:
                try:
                    self.driver.disconnect()
                finally:
                    self.driver = None
                    self.driver_name = None
                    self.params = {}
            return self.status_dict()

    def require_driver(self) -> PlcDriver:
        if self.driver is None:
            raise HTTPException(
                status_code=400,
                detail="No PLC connected. Connect to a target or use offline compile/preview.",
            )
        return self.driver


_OMRON_BIT_RE = re.compile(r"^\s*([A-Za-z]+)\s*(\d+)\.(\d{1,2})\s*$")


def _poll_operand_bool(driver: PlcDriver, driver_name: str, operand: str) -> bool | None:
    try:
        if driver_name == "openplc" and isinstance(driver, OpenPlcDriver):
            return driver.read_operand_bool(operand)
        if driver_name == "easycon_fx3ue" and isinstance(driver, EasyconFX3UEDriver):
            return driver.read_coil(operand)
        if driver_name == "omron_cp1e":
            m = _OMRON_BIT_RE.match(operand)
            if m:
                return driver.read_bit(m.group(1).upper(), int(m.group(2)), int(m.group(3)))
            ch, bit = parse_cio_bit_operand(operand)
            return driver.read_bit("CIO", ch, bit)
    except Exception:
        return None
    return None


def create_app(
    session_manager: SessionManager | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    """Create the FastAPI application serving API routes and the Ladder SPA."""
    app = FastAPI(
        title="Ladder Localhost IDE",
        description="Hardware-agnostic PLC Ladder editor & register workbench (educational/research use).",
        version="0.1.0",
    )
    session = session_manager or SessionManager()
    app.state.session = session
    dist_dir = static_dir or STATIC_DIR

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": "ladder"}

    @app.get("/api/drivers")
    def list_drivers() -> list[dict[str, Any]]:
        return [cls.capabilities().model_dump(mode="json") for cls in registry.list_drivers()]

    @app.get("/api/discover")
    def discover() -> list[dict[str, Any]]:
        return [d.model_dump(mode="json") for d in registry.discover_all()]

    @app.get("/api/session")
    def get_session() -> dict[str, Any]:
        return session.status_dict()

    @app.post("/api/session/connect")
    def connect_session(req: ConnectRequest) -> dict[str, Any]:
        try:
            return session.connect(req.driver, req.params)
        except PlcDriverError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/session/disconnect")
    def disconnect_session() -> dict[str, Any]:
        return session.disconnect()

    @app.get("/api/plc/info")
    def plc_info() -> dict[str, Any]:
        with session._lock:
            drv = session.require_driver()
            try:
                return drv.get_info().model_dump(mode="json")
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/plc/status")
    def plc_status() -> dict[str, Any]:
        with session._lock:
            drv = session.require_driver()
            try:
                return drv.get_status().model_dump(mode="json")
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/memory/read")
    def memory_read(req: MemoryReadRequest) -> dict[str, Any]:
        with session._lock:
            drv = session.require_driver()
            try:
                return drv.read_memory(req.area, req.address, count=req.count).model_dump(mode="json")
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/memory/write")
    def memory_write(req: MemoryWriteRequest) -> dict[str, Any]:
        if not req.dry_run and not req.confirm:
            raise HTTPException(
                status_code=400,
                detail="Refusing live PLC memory write without confirm=True.",
            )
        with session._lock:
            drv = session.require_driver()
            try:
                return drv.write_memory(
                    req.area, req.address, req.values, dry_run=req.dry_run
                ).model_dump(mode="json")
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/bit/read")
    def bit_read(req: BitReadRequest) -> dict[str, Any]:
        with session._lock:
            drv = session.require_driver()
            try:
                val = drv.read_bit(req.area, req.word, req.bit)
                return {"area": req.area.upper(), "word": req.word, "bit": req.bit, "value": val}
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/bit/write")
    def bit_write(req: BitWriteRequest) -> dict[str, Any]:
        if not req.dry_run and not req.confirm:
            raise HTTPException(
                status_code=400,
                detail="Refusing live PLC bit write without confirm=True.",
            )
        with session._lock:
            drv = session.require_driver()
            try:
                return drv.write_bit(
                    req.area, req.word, req.bit, req.value, dry_run=req.dry_run
                ).model_dump(mode="json")
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/ladder/read")
    def ladder_read(driver: str = "openplc") -> dict[str, Any]:
        with session._lock:
            if session.driver is not None:
                try:
                    return session.driver.read_ladder_ir().model_dump(mode="json")
                except PlcDriverError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _starter_program_for_driver(driver).model_dump(mode="json")

    @app.post("/api/ladder/compile")
    def ladder_compile(req: LadderCompileRequest) -> dict[str, Any]:
        try:
            drv_cls = registry.get(req.driver)
            drv = drv_cls()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return drv.compile_ladder_ir(req.program).model_dump(mode="json")

    @app.post("/api/ladder/upload")
    def ladder_upload(req: LadderUploadRequest) -> dict[str, Any]:
        if not req.dry_run and not req.confirm:
            raise HTTPException(
                status_code=400,
                detail="Refusing live PLC ladder upload without confirm=True.",
            )
        with session._lock:
            if req.dry_run and session.driver is None:
                try:
                    drv = registry.get(req.driver)()
                    return drv.write_ladder_ir(req.program, dry_run=True)
                except PlcDriverError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            drv = session.require_driver()
            try:
                return drv.write_ladder_ir(req.program, dry_run=req.dry_run)
            except PlcDriverError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/ladder/poll")
    def ladder_poll(req: LadderPollRequest) -> dict[str, Any]:
        with session._lock:
            if session.driver is None or session.driver_name is None:
                return {"connected": False, "states": {}}
            states: dict[str, bool] = {}
            for op in req.operands:
                if not op or op in states:
                    continue
                val = _poll_operand_bool(session.driver, session.driver_name, op)
                if val is not None:
                    states[op] = val
            return {"connected": True, "states": states}

    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/", response_model=None)
    def serve_index() -> FileResponse | HTMLResponse:
        index_file = dist_dir / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return HTMLResponse(
            content=(
                "<html><body style='font-family:monospace;padding:24px'>"
                "<h1>Ladder UI bundle not built yet</h1>"
                "<p>Run <code>cd ui && bun install && bun run build</code> to build the localhost editor.</p>"
                "</body></html>"
            ),
            status_code=503,
        )

    return app


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the uvicorn server for the Ladder localhost IDE."""
    uvicorn.run(create_app(), host=host, port=port, log_level="info")
