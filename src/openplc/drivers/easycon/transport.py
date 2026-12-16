"""TCP socket transport for Easycon FX3UE Ethernet PLCs (port 5556)."""

from __future__ import annotations

import socket
import time

from openplc.core.driver import PlcTransport, PlcTransportError

DEFAULT_EASYCON_HOST = "192.168.1.10"
DEFAULT_EASYCON_PORT = 5556


class EasyconTcpTransport(PlcTransport):
    """TCP stream transport for Easycon FX3UE / W5500 MELSOFT port 5556."""

    def __init__(
        self,
        host: str = DEFAULT_EASYCON_HOST,
        port: int = DEFAULT_EASYCON_PORT,
        connect_timeout_ms: int = 1000,
    ) -> None:
        self.host = host
        self.port = port
        self.connect_timeout_ms = connect_timeout_ms
        self._sock: socket.socket | None = None

    @property
    def is_open(self) -> bool:
        return self._sock is not None

    def open(self) -> None:
        if self.is_open:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(max(0.05, self.connect_timeout_ms / 1000.0))
        try:
            sock.connect((self.host, self.port))
        except OSError as exc:
            try:
                sock.close()
            except OSError:
                pass
            raise PlcTransportError(
                f"Failed to connect to Easycon PLC at {self.host}:{self.port}: {exc}"
            ) from exc
        self._sock = sock

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 4096) -> bytes:
        if self._sock is None:
            raise PlcTransportError("Easycon TCP transport is not open. Call connect() first.")

        deadline = time.monotonic() + max(0.05, timeout_ms / 1000.0)
        try:
            self._sock.settimeout(max(0.05, timeout_ms / 1000.0))
            self._sock.sendall(payload)

            buf = bytearray()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if not buf:
                        raise PlcTransportError(
                            f"Easycon TCP exchange timed out after {timeout_ms} ms."
                        )
                    break

                self._sock.settimeout(remaining)
                chunk = self._sock.recv(read_size)
                if not chunk:
                    if not buf:
                        raise PlcTransportError(
                            f"Easycon PLC at {self.host}:{self.port} closed the connection."
                        )
                    break

                buf.extend(chunk)
                # Single-byte ENQ ACK (0x06) or NAK (0x15)
                if len(buf) == 1 and buf[0] in (0x06, 0x15):
                    break

                # Standard response frame: 0x02 + ASCII-hex + 0x03 + 2-char checksum
                if buf[0] == 0x02:
                    etx_idx = buf.find(0x03, 1)
                    if etx_idx != -1 and len(buf) >= etx_idx + 3:
                        break
                    continue

                # Unexpected non-0x02 reply: return what was received
                break

            return bytes(buf)
        except socket.timeout as exc:
            raise PlcTransportError(
                f"Easycon TCP exchange timed out after {timeout_ms} ms: {exc}"
            ) from exc
        except OSError as exc:
            raise PlcTransportError(
                f"Easycon TCP socket error with {self.host}:{self.port}: {exc}"
            ) from exc
