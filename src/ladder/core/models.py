"""Core data models for universal PLC discovery, transport inspection, and memory I/O."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class TransportType(str, Enum):
    """Physical or logical transport used to talk to a PLC."""

    USB = "usb"
    SERIAL = "serial"
    ETHERNET_UDP = "ethernet_udp"
    ETHERNET_TCP = "ethernet_tcp"
    MOCK = "mock"


class PlcMode(str, Enum):
    """Normalized CPU operating mode across PLC vendors."""

    RUN = "run"
    MONITOR = "monitor"
    PROGRAM = "program"
    UNKNOWN = "unknown"


class MemoryDataType(str, Enum):
    """Data unit addressed during memory operations."""

    WORD = "word"
    BIT = "bit"
    DWORD = "dword"


class UsbEndpointInfo(BaseModel):
    """USB endpoint descriptor summary."""

    address: int
    direction: Literal["IN", "OUT"]
    transfer_type: str
    max_packet_size: int


class UsbDeviceDescriptor(BaseModel):
    """Detailed USB descriptor and accessibility status."""

    vendor_id: int
    product_id: int
    vendor_hex: str
    product_hex: str
    bus: int | None = None
    address: int | None = None
    manufacturer: str | None = None
    product: str | None = None
    serial_number: str | None = None
    device_class: int | None = None
    device_subclass: int | None = None
    device_protocol: int | None = None
    configuration_value: int | None = None
    interface_number: int | None = None
    alternate_setting: int | None = None
    endpoints: list[UsbEndpointInfo] = Field(default_factory=list)
    backend_available: bool = True
    accessible: bool = False
    error: str | None = None


class DiscoveredDevice(BaseModel):
    """Represents a PLC or PLC-like hardware device discovered on the host."""

    vendor: str
    model_hint: str
    driver_name: str
    transport: TransportType
    identifier: str
    friendly_name: str
    vid: int | None = None
    pid: int | None = None
    driver_service: str | None = None
    windows_status: str | None = None
    windows_error_code: int | None = None
    ready: bool = False
    diagnostics: str | None = None
    notes: list[str] = Field(default_factory=list)


class PlcInfo(BaseModel):
    """Normalized PLC hardware and firmware identification."""

    vendor: str
    model: str
    firmware_version: str | None = None
    series: str | None = None
    transport: TransportType
    raw_response_hex: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlcStatus(BaseModel):
    """Normalized PLC CPU execution and fault status."""

    mode: PlcMode
    fatal_error: bool = False
    non_fatal_error: bool = False
    error_code: int | None = None
    raw_status_bytes_hex: str | None = None
    message: str | None = None


class MemoryAddress(BaseModel):
    """Structured PLC memory address reference."""

    area: str
    address: int
    bit: int | None = None
    data_type: MemoryDataType = MemoryDataType.WORD


class ReadResult(BaseModel):
    """Result of a PLC memory read operation."""

    area: str
    address: int
    count: int
    values: list[int]
    hex_values: list[str]
    bit: int | None = None
    raw_response_hex: str | None = None


class WriteResult(BaseModel):
    """Result of a PLC memory write operation."""

    area: str
    address: int
    values: list[int]
    bit: int | None = None
    dry_run: bool = False
    acknowledged: bool = False
    raw_response_hex: str | None = None


class ProbeAttempt(BaseModel):
    """Result of a single read-only protocol/framing probe."""

    profile_name: str
    request_hex: str
    response_hex: str | None = None
    success: bool = False
    parsed_summary: str | None = None
    error: str | None = None
