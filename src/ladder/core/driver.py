"""Abstract transport and driver interfaces for universal PLC communication."""

from __future__ import annotations

from abc import ABC, abstractmethod
from types import TracebackType
from typing import Any

from ladder.core.ladder_ir import DriverCapabilities, LadderCompileResult, LadderProgram
from ladder.core.models import (
    DiscoveredDevice,
    PlcInfo,
    PlcStatus,
    ReadResult,
    WriteResult,
)


class PlcDriverError(Exception):
    """Base exception for all ladder driver errors."""


class PlcTransportError(PlcDriverError):
    """Raised when the physical/OS transport cannot communicate with the PLC."""


class PlcAccessDeniedError(PlcTransportError):
    """Raised when OS permissions or driver binding prevent opening the device."""


class PlcProtocolError(PlcDriverError):
    """Raised when PLC protocol framing or response status indicates an error."""


class PlcTransport(ABC):
    """Low-level byte transport (USB bulk, serial, UDP/TCP, or mock)."""

    @property
    @abstractmethod
    def is_open(self) -> bool:
        """Return True when the underlying transport handle is open."""

    @abstractmethod
    def open(self) -> None:
        """Open the transport connection to the target device."""

    @abstractmethod
    def close(self) -> None:
        """Close the transport connection and release OS handles."""

    @abstractmethod
    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 512) -> bytes:
        """Send a request payload and read the corresponding response bytes."""

    def __enter__(self) -> PlcTransport:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()


class PlcDriver(ABC):
    """High-level vendor-agnostic PLC driver contract."""

    name: str = "base"
    vendor: str = "Unknown"
    supported_models: tuple[str, ...] = ()

    @classmethod
    @abstractmethod
    def discover(cls) -> list[DiscoveredDevice]:
        """Discover candidate devices matching this driver on the current host."""

    @abstractmethod
    def connect(self) -> None:
        """Establish communication with the PLC."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close communication with the PLC."""

    @abstractmethod
    def get_info(self) -> PlcInfo:
        """Read controller identification (model, series, firmware)."""

    @abstractmethod
    def get_status(self) -> PlcStatus:
        """Read current CPU run mode and fault flags."""

    @abstractmethod
    def read_memory(self, area: str, address: int, count: int = 1) -> ReadResult:
        """Read one or more words from the specified memory area."""

    @abstractmethod
    def write_memory(
        self,
        area: str,
        address: int,
        values: list[int],
        dry_run: bool = False,
    ) -> WriteResult:
        """Write one or more words to the specified memory area."""

    @abstractmethod
    def read_bit(self, area: str, word: int, bit: int) -> bool:
        """Read a single boolean bit from a bit-addressable area."""

    @abstractmethod
    def write_bit(
        self,
        area: str,
        word: int,
        bit: int,
        value: bool,
        dry_run: bool = False,
    ) -> WriteResult:
        """Write a single boolean bit in a bit-addressable area."""

    @abstractmethod
    def raw_exchange(self, payload: bytes, timeout_ms: int = 2000) -> bytes:
        """Send raw transport bytes for protocol research and diagnostics."""

    @classmethod
    def capabilities(cls) -> DriverCapabilities:
        """Return self-contained capabilities, memory areas, and instruction set for this driver."""
        return DriverCapabilities(
            driver_name=cls.name,
            vendor=cls.vendor,
            display_name=f"{cls.vendor} ({cls.name})",
            supported_models=list(cls.supported_models),
        )

    def read_ladder_ir(self) -> LadderProgram:
        """Read the active program from the PLC and convert it to LadderProgram IR."""
        raise NotImplementedError(f"Driver '{self.name}' does not implement read_ladder_ir().")

    def compile_ladder_ir(self, program: LadderProgram) -> LadderCompileResult:
        """Validate and compile a LadderProgram IR into the target driver's native representation."""
        raise NotImplementedError(f"Driver '{self.name}' does not implement compile_ladder_ir().")

    def write_ladder_ir(
        self,
        program: LadderProgram,
        *,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Compile and write a LadderProgram IR to the PLC (dry-run by default when requested)."""
        raise NotImplementedError(f"Driver '{self.name}' does not implement write_ladder_ir().")

    def __enter__(self) -> PlcDriver:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.disconnect()
