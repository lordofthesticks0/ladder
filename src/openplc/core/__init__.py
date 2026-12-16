"""Core abstractions, models, and registry for openplc."""

from openplc.core.driver import (
    PlcAccessDeniedError,
    PlcDriver,
    PlcDriverError,
    PlcProtocolError,
    PlcTransport,
    PlcTransportError,
)
from openplc.core.models import (
    DiscoveredDevice,
    MemoryAddress,
    MemoryDataType,
    PlcInfo,
    PlcMode,
    PlcStatus,
    ProbeAttempt,
    ReadResult,
    TransportType,
    UsbDeviceDescriptor,
    UsbEndpointInfo,
    WriteResult,
)
from openplc.core.registry import DriverRegistry, registry

__all__ = [
    "DiscoveredDevice",
    "DriverRegistry",
    "MemoryAddress",
    "MemoryDataType",
    "PlcAccessDeniedError",
    "PlcDriver",
    "PlcDriverError",
    "PlcInfo",
    "PlcMode",
    "PlcProtocolError",
    "PlcStatus",
    "PlcTransport",
    "PlcTransportError",
    "ProbeAttempt",
    "ReadResult",
    "TransportType",
    "UsbDeviceDescriptor",
    "UsbEndpointInfo",
    "WriteResult",
    "registry",
]
