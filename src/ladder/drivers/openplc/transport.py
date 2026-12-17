"""Modbus TCP & RTU transports plus an in-memory Modbus slave backend for tests/simulation."""

from __future__ import annotations

from abc import ABC, abstractmethod

from pymodbus import FramerType
from pymodbus.client import ModbusSerialClient, ModbusTcpClient

from ladder.core.driver import PlcProtocolError, PlcTransportError


class ModbusBackend(ABC):
    """Abstract Modbus PDU operations so TCP, RTU, and in-memory backends share one driver."""

    @property
    @abstractmethod
    def is_open(self) -> bool:
        """Return True if the Modbus client connection is open."""

    @abstractmethod
    def open(self) -> None:
        """Open the Modbus transport."""

    @abstractmethod
    def close(self) -> None:
        """Close the Modbus transport."""

    @abstractmethod
    def read_coils(self, address: int, count: int) -> list[bool]:
        """Read coils (FC 01)."""

    @abstractmethod
    def write_coil(self, address: int, value: bool) -> None:
        """Write single coil (FC 05)."""

    @abstractmethod
    def write_coils(self, address: int, values: list[bool]) -> None:
        """Write multiple coils (FC 15)."""

    @abstractmethod
    def read_discrete_inputs(self, address: int, count: int) -> list[bool]:
        """Read discrete inputs (FC 02)."""

    @abstractmethod
    def read_holding_registers(self, address: int, count: int) -> list[int]:
        """Read holding registers (FC 03)."""

    @abstractmethod
    def write_register(self, address: int, value: int) -> None:
        """Write single holding register (FC 06)."""

    @abstractmethod
    def write_registers(self, address: int, values: list[int]) -> None:
        """Write multiple holding registers (FC 16)."""

    @abstractmethod
    def read_input_registers(self, address: int, count: int) -> list[int]:
        """Read input registers (FC 04)."""


class _PymodbusBackendBase(ModbusBackend):
    """Shared pymodbus 3.x client wrapper using `device_id`."""

    def __init__(self, unit_id: int = 1) -> None:
        self.unit_id = unit_id
        self._client: ModbusTcpClient | ModbusSerialClient | None = None
        self._opened = False

    @abstractmethod
    def _create_client(self) -> ModbusTcpClient | ModbusSerialClient:
        """Instantiate the concrete pymodbus client."""

    @property
    def is_open(self) -> bool:
        return self._opened and self._client is not None

    def open(self) -> None:
        client = self._create_client()
        if not client.connect():
            raise PlcTransportError("Failed to connect to Modbus target.")
        self._client = client
        self._opened = True

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None
                self._opened = False

    def _require_client(self) -> ModbusTcpClient | ModbusSerialClient:
        if self._client is None or not self._opened:
            raise PlcTransportError("Modbus transport is not open. Call connect() first.")
        return self._client

    @staticmethod
    def _check_response(resp, op: str) -> None:
        if resp is None:
            raise PlcTransportError(f"Modbus {op} returned no response.")
        if resp.isError():
            raise PlcProtocolError(f"Modbus {op} failed: {resp}")

    def read_coils(self, address: int, count: int) -> list[bool]:
        client = self._require_client()
        resp = client.read_coils(address, count=count, device_id=self.unit_id)
        self._check_response(resp, "read_coils")
        return [bool(b) for b in resp.bits[:count]]

    def write_coil(self, address: int, value: bool) -> None:
        client = self._require_client()
        resp = client.write_coil(address, bool(value), device_id=self.unit_id)
        self._check_response(resp, "write_coil")

    def write_coils(self, address: int, values: list[bool]) -> None:
        client = self._require_client()
        resp = client.write_coils(address, [bool(v) for v in values], device_id=self.unit_id)
        self._check_response(resp, "write_coils")

    def read_discrete_inputs(self, address: int, count: int) -> list[bool]:
        client = self._require_client()
        resp = client.read_discrete_inputs(address, count=count, device_id=self.unit_id)
        self._check_response(resp, "read_discrete_inputs")
        return [bool(b) for b in resp.bits[:count]]

    def read_holding_registers(self, address: int, count: int) -> list[int]:
        client = self._require_client()
        resp = client.read_holding_registers(address, count=count, device_id=self.unit_id)
        self._check_response(resp, "read_holding_registers")
        return [int(r) & 0xFFFF for r in resp.registers[:count]]

    def write_register(self, address: int, value: int) -> None:
        client = self._require_client()
        resp = client.write_register(address, int(value) & 0xFFFF, device_id=self.unit_id)
        self._check_response(resp, "write_register")

    def write_registers(self, address: int, values: list[int]) -> None:
        client = self._require_client()
        resp = client.write_registers(
            address,
            [int(v) & 0xFFFF for v in values],
            device_id=self.unit_id,
        )
        self._check_response(resp, "write_registers")

    def read_input_registers(self, address: int, count: int) -> list[int]:
        client = self._require_client()
        resp = client.read_input_registers(address, count=count, device_id=self.unit_id)
        self._check_response(resp, "read_input_registers")
        return [int(r) & 0xFFFF for r in resp.registers[:count]]


class ModbusTcpBackend(_PymodbusBackendBase):
    """Modbus TCP backend over IPv4/IPv6 sockets."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 502,
        unit_id: int = 1,
        timeout_s: float = 2.0,
    ) -> None:
        super().__init__(unit_id=unit_id)
        self.host = host
        self.port = port
        self.timeout_s = timeout_s

    def _create_client(self) -> ModbusTcpClient:
        return ModbusTcpClient(host=self.host, port=self.port, timeout=self.timeout_s)


class ModbusRtuBackend(_PymodbusBackendBase):
    """Modbus RTU serial backend over RS-485 / USB-serial."""

    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: int = 1,
        unit_id: int = 1,
        timeout_s: float = 2.0,
    ) -> None:
        super().__init__(unit_id=unit_id)
        self.port = port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self.timeout_s = timeout_s

    def _create_client(self) -> ModbusSerialClient:
        return ModbusSerialClient(
            port=self.port,
            framer=FramerType.RTU,
            baudrate=self.baudrate,
            bytesize=self.bytesize,
            parity=self.parity,
            stopbits=self.stopbits,
            timeout=self.timeout_s,
        )


class InMemoryModbusBackend(ModbusBackend):
    """In-memory Modbus register/coil backend for deterministic offline testing & simulation."""

    def __init__(self) -> None:
        self._open = False
        self.coils: dict[int, bool] = {}
        self.discrete_inputs: dict[int, bool] = {}
        self.holding_registers: dict[int, int] = {}
        self.input_registers: dict[int, int] = {}

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    def _ensure_open(self) -> None:
        if not self._open:
            raise PlcTransportError("InMemoryModbusBackend is not open.")

    def read_coils(self, address: int, count: int) -> list[bool]:
        self._ensure_open()
        return [bool(self.coils.get(address + i, False)) for i in range(count)]

    def write_coil(self, address: int, value: bool) -> None:
        self._ensure_open()
        self.coils[address] = bool(value)

    def write_coils(self, address: int, values: list[bool]) -> None:
        self._ensure_open()
        for i, val in enumerate(values):
            self.coils[address + i] = bool(val)

    def read_discrete_inputs(self, address: int, count: int) -> list[bool]:
        self._ensure_open()
        return [bool(self.discrete_inputs.get(address + i, False)) for i in range(count)]

    def read_holding_registers(self, address: int, count: int) -> list[int]:
        self._ensure_open()
        return [int(self.holding_registers.get(address + i, 0)) & 0xFFFF for i in range(count)]

    def write_register(self, address: int, value: int) -> None:
        self._ensure_open()
        self.holding_registers[address] = int(value) & 0xFFFF

    def write_registers(self, address: int, values: list[int]) -> None:
        self._ensure_open()
        for i, val in enumerate(values):
            self.holding_registers[address + i] = int(val) & 0xFFFF

    def read_input_registers(self, address: int, count: int) -> list[int]:
        self._ensure_open()
        return [int(self.input_registers.get(address + i, 0)) & 0xFFFF for i in range(count)]
