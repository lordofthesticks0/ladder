"""Transparent TCP logging proxy for capturing GX Works2 <-> Easycon FX3UE traffic.

Usage:
    python tools/easycon_tcp_proxy.py --target-host 192.168.1.10 --target-port 5556
"""

from __future__ import annotations

import argparse
import json
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


def _ascii_preview(data: bytes) -> str:
    return "".join(chr(b) if 32 <= b <= 126 else f"\\x{b:02x}" for b in data)


class CaptureLogger:
    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._seq = 0

    def log(self, conn_id: int, direction: str, data: bytes) -> None:
        with self._lock:
            self._seq += 1
            entry = {
                "seq": self._seq,
                "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "t_mono": round(time.monotonic(), 6),
                "conn": conn_id,
                "dir": direction,
                "len": len(data),
                "hex": data.hex(" "),
                "ascii": _ascii_preview(data),
            }
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
            print(
                f"[{entry['seq']:04d}] conn={conn_id} {direction:2s} ({len(data):4d}B) {entry['ascii'][:120]}",
                flush=True,
            )


def _pipe(
    src: socket.socket,
    dst: socket.socket,
    conn_id: int,
    direction: str,
    logger: CaptureLogger,
) -> None:
    try:
        while True:
            data = src.recv(4096)
            if not data:
                break
            logger.log(conn_id, direction, data)
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def _handle_client(
    client_sock: socket.socket,
    client_addr: tuple[str, int],
    conn_id: int,
    target_host: str,
    target_port: int,
    logger: CaptureLogger,
) -> None:
    print(f"[conn={conn_id}] OPEN from {client_addr[0]}:{client_addr[1]}", flush=True)
    upstream: socket.socket | None = None
    try:
        upstream = socket.create_connection((target_host, target_port), timeout=5.0)
        upstream.settimeout(None)
        client_sock.settimeout(None)
        t1 = threading.Thread(
            target=_pipe, args=(client_sock, upstream, conn_id, "TX", logger), daemon=True
        )
        t2 = threading.Thread(
            target=_pipe, args=(upstream, client_sock, conn_id, "RX", logger), daemon=True
        )
        t1.start()
        t2.start()
        t1.join()
        t2.join()
    except OSError as exc:
        print(f"[conn={conn_id}] ERROR: {exc}", flush=True)
    finally:
        for sock in (upstream, client_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        print(f"[conn={conn_id}] CLOSE", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="TCP logging proxy for GX Works2 <-> Easycon FX3UE")
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=5556)
    parser.add_argument("--target-host", default="192.168.1.10")
    parser.add_argument("--target-port", type=int, default=5556)
    parser.add_argument(
        "--log",
        default="captures/gxworks2_capture.jsonl",
        help="Path to JSONL capture file",
    )
    args = parser.parse_args()

    logger = CaptureLogger(Path(args.log))
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((args.listen_host, args.listen_port))
    server.listen(8)
    print(
        f"Listening on {args.listen_host}:{args.listen_port} -> {args.target_host}:{args.target_port} "
        f"(log: {args.log})",
        flush=True,
    )

    conn_id = 0
    try:
        while True:
            client_sock, client_addr = server.accept()
            conn_id += 1
            threading.Thread(
                target=_handle_client,
                args=(client_sock, client_addr, conn_id, args.target_host, args.target_port, logger),
                daemon=True,
            ).start()
    except KeyboardInterrupt:
        print("Shutting down proxy.", flush=True)
    finally:
        server.close()


if __name__ == "__main__":
    main()
