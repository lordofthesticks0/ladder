"""End-to-end offline tests for EasyconFX3UEDriver using a mock PlcTransport."""

import json
import struct
from pathlib import Path

import pytest

from openplc.core.driver import PlcProtocolError, PlcTransport
from openplc.core.models import PlcMode
from openplc.drivers.easycon.fx3ue import EasyconFX3UEDriver
from openplc.drivers.easycon.protocol import FX_REQ_STX, build_fx_frame


class MockEasyconTransport(PlcTransport):
    """In-memory mock simulating an Easycon FX3UE PLC over TCP 5556."""

    def __init__(self) -> None:
        self._open = False
        self.mem: bytearray = bytearray(0x10000)
        self.prog: bytearray = bytearray(b"\xff" * 0x10000)

        # Populate D8000..D8511 (at E00 0x8000)
        self._write_u16(0x8000 + 0 * 2, 200)
        self._write_u16(0x8000 + 1 * 2, 24319)
        self._write_u16(0x8000 + 2 * 2, 32)
        self._write_u16(0x8000 + 13 * 2, 50)
        self._write_u16(0x8000 + 14 * 2, 10)
        self._write_u16(0x8000 + 15 * 2, 16)
        self._write_u16(0x8000 + 16 * 2, 16)
        self._write_u16(0x8000 + 17 * 2, 12)
        self._write_u16(0x8000 + 18 * 2, 2026)
        self._write_u16(0x8000 + 63 * 2, 6399)
        self._write_u16(0x8000 + 69 * 2, 32000)
        self._write_u16(0x8000 + 380 * 2, 0x010A)
        self._write_u16(0x8000 + 381 * 2, 0xC0A8)
        self._write_u16(0x8000 + 382 * 2, 0xFF00)
        self._write_u16(0x8000 + 383 * 2, 0xFFFF)
        self._write_u16(0x8000 + 384 * 2, 0x0101)
        self._write_u16(0x8000 + 385 * 2, 0xC0A8)
        self._write_u16(0x8000 + 413 * 2, 4)
        self._write_u16(0x8000 + 415 * 2, 0x9820)
        self._write_u16(0x8000 + 416 * 2, 0x4C01)
        self._write_u16(0x8000 + 417 * 2, 0xE001)
        self._write_u16(0x8000 + 418 * 2, 911)

        # Populate M8000 (RUN) & M8063 (ENET non-fatal) at E00 0x8C00
        self.mem[0x8C00] = 0x01
        self.mem[0x8C07] = 0x80

        # Populate D800 = 2731, D840 = 6.0126 float, C235 = 11, Y001 = ON
        self._write_u16(0x4000 + 800 * 2, 2731)
        self.mem[0x4000 + 840 * 2 : 0x4000 + 842 * 2] = struct.pack("<f", 6.0126)
        struct.pack_into("<I", self.mem, 0x0C8C, 11)
        self.mem[0x8BC0] = 0x02

        # Populate E01 0x8000..0x805B params + 0x8060..0x80BF W5500 config + 0x805C.. ladder
        self.prog[0x8000:0x8002] = b"\x10\x00"
        self.prog[0x8008:0x8030] = b" " * 40
        self.prog[0x8060:0x80C0] = bytes.fromhex(
            "7a00e8110a01a8c000ffffff0101a8c0"
            "0000100300000001b415000000000000"
            "00b41500000000000000b41500000000"
            "000000b41500000000000000b4150000"
            "0000000000f60100000000000000b715"
            "000000007b0000b41500000000000000"
        )
        # Actual E01 program buffer starts at 0x805C (we store ladder at 0x9000 internally when addr>=0x805C)
        self.ladder_words = bytes.fromhex("0434 faff 6458 0ac8 fcff 6f58 14c8 28c8 0f00")

    def _write_u16(self, addr: int, val: int) -> None:
        struct.pack_into("<H", self.mem, addr, val)

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 4096) -> bytes:
        if payload == b"\x05":
            return b"\x06"
        if not payload or payload[0] != FX_REQ_STX:
            return b""
        etx_idx = payload.find(0x03, 1)
        if etx_idx == -1:
            return b""
        cmd_str = payload[1:etx_idx].decode("ascii")
        if cmd_str.startswith("E00"):
            addr = int(cmd_str[3:7], 16)
            n = int(cmd_str[7:9], 16)
            data = bytes(self.mem[addr : addr + n])
            return build_fx_frame(data.hex().upper().encode("ascii"), stx=0x02)
        if cmd_str.startswith("E01"):
            addr = int(cmd_str[3:7], 16)
            n = int(cmd_str[7:9], 16)
            if addr < 0x8000:
                return b"\x15"
            if addr == 0x8000:
                data = bytes(self.prog[0x8000 : 0x8000 + n])
            else:
                off = addr - 0x805C
                padded = self.ladder_words + b"\xff" * 512
                data = padded[off : off + n]
            return build_fx_frame(data.hex().upper().encode("ascii"), stx=0x02)
        if cmd_str.startswith("E10"):
            addr = int(cmd_str[3:7], 16)
            n = int(cmd_str[7:9], 16)
            data = bytes.fromhex(cmd_str[9:])
            self.mem[addr : addr + n] = data[:n]
            return b"\x06"
        if cmd_str.startswith(("E7", "E8")) and len(cmd_str) == 6:
            lo = int(cmd_str[2:4], 16)
            hi = int(cmd_str[4:6], 16)
            bit_addr = (hi << 8) | lo
            is_on = cmd_str.startswith("E7")
            byte_addr = 0x8000 + (bit_addr // 8)
            bit_in_byte = bit_addr % 8
            if is_on:
                self.mem[byte_addr] |= 1 << bit_in_byte
            else:
                self.mem[byte_addr] &= ~(1 << bit_in_byte)
            # Simulate Remote STOP (M8037 ON) and Remote RUN (M8035+M8036 ON with M8037 OFF)
            if bit_addr == 0x6025 and is_on:
                self.mem[0x8C00] = (self.mem[0x8C00] & ~0x01) | 0x02
            elif bit_addr == 0x6024 and is_on and not (self.mem[0x8C04] & (1 << 5)):
                self.mem[0x8C00] = (self.mem[0x8C00] | 0x01) & ~0x02
            return b"\x06"
        if cmd_str == "F71805C1FD5C0FF":
            self._staging = bytearray(b"\xff" * 4096)
            return b"\x06"
        if cmd_str.startswith("E11"):
            addr = int(cmd_str[3:7], 16)
            n = int(cmd_str[7:9], 16)
            data = bytes.fromhex(cmd_str[9:])[:n]
            if addr >= 0x805C:
                off = addr - 0x805C
                if not hasattr(self, "_staging"):
                    self._staging = bytearray(b"\xff" * 4096)
                if off + len(data) > len(self._staging):
                    self._staging.extend(b"\xff" * (off + len(data) - len(self._staging)))
                self._staging[off : off + len(data)] = data
            return b"\x06"
        if cmd_str == "B":
            if hasattr(self, "_staging"):
                self.ladder_words = bytes(self._staging)
            return b"\x06"
        if cmd_str in ("EEA2001FFFF", "E67"):
            return b"\x06"
        return b"\x15"


def test_easycon_driver_info_status_memory_and_backup(tmp_path: Path) -> None:
    transport = MockEasyconTransport()
    with EasyconFX3UEDriver(host="192.168.1.10", port=5556, transport=transport) as plc:
        assert plc.ping_enq() is True
        info = plc.get_info()
        assert info.model == "FX3UE"
        assert info.firmware_version == "3.19"
        assert info.metadata["ip_address"] == "192.168.1.10"

        status = plc.get_status()
        assert status.mode == PlcMode.RUN
        assert status.fatal_error is False
        assert status.non_fatal_error is True
        assert status.error_code == 6399

        d800 = plc.read_memory("D", 800, count=1)
        assert d800.values == [2731]
        assert pytest.approx(plc.read_float(840), rel=1e-4) == 6.0126
        assert plc.read_memory("C", 235, count=1).values == [11]
        assert plc.read_bit("Y", 0, 1) is True
        assert plc.read_coil("Y001") is True
        assert plc.read_coil("M8000") is True

        dry_mem = plc.write_memory("D", 100, [0x1234], dry_run=True)
        assert dry_mem.dry_run is True
        assert dry_mem.acknowledged is False
        assert transport.mem[0x4000 + 100 * 2 : 0x4000 + 101 * 2] == b"\x00\x00"

        live_mem = plc.write_memory("D", 100, [0x1234], dry_run=False)
        assert live_mem.acknowledged is True
        assert plc.read_memory("D", 100, count=1).values == [0x1234]

        dry_bit = plc.write_bit("M", 0, 3, True, dry_run=True)
        assert dry_bit.dry_run is True
        assert transport.mem[0x8800] == 0x00

        live_bit = plc.write_bit("M", 0, 3, True, dry_run=False)
        assert live_bit.acknowledged is True
        assert plc.read_bit("M", 0, 3) is True

        prog = plc.read_ladder()
        assert prog.unknown_count == 0
        assert prog.mnemonics[-1] == "END"

        out_bin = tmp_path / "easycon_backup.bin"
        meta = plc.backup_program(out_bin)
        assert out_bin.exists()
        assert out_bin.with_suffix(".json").exists()
        assert meta["size_bytes"] == len(transport.ladder_words)
        sidecar = json.loads(out_bin.with_suffix(".json").read_text(encoding="utf-8"))
        assert sidecar["enet_config"]["ip_address"] == "192.168.1.10"


def test_easycon_driver_rejects_oob_and_readonly_writes() -> None:
    transport = MockEasyconTransport()
    with EasyconFX3UEDriver(transport=transport) as plc:
        with pytest.raises(PlcProtocolError, match="out of range"):
            plc.read_memory("D", 9999)
        with pytest.raises(PlcProtocolError, match="read-only"):
            plc.write_bit("X", 0, 0, True, dry_run=True)


def test_easycon_driver_stop_run_force_and_ladder_upload(tmp_path: Path) -> None:
    transport = MockEasyconTransport()
    with EasyconFX3UEDriver(host="192.168.1.10", port=5556, transport=transport) as plc:
        # Force coil E7/E8
        dry_force = plc.force_coil("M1534", True, dry_run=True)
        assert dry_force.dry_run is True
        assert plc.read_coil("M1534") is False

        live_force = plc.force_coil("M1534", True, dry_run=False)
        assert live_force.acknowledged is True
        assert plc.read_coil("M1534") is True
        plc.force_coil("M1534", False, dry_run=False)
        assert plc.read_coil("M1534") is False

        # STOP & RUN
        st_stop = plc.stop()
        assert st_stop.mode == PlcMode.PROGRAM
        st_run = plc.run()
        assert st_run.mode == PlcMode.RUN

        # Dry-run & live compiled ladder upload + readback verification
        dry_up = plc.upload_ladder(["LD M1534", "OUT M1535", "END"], dry_run=True)
        assert dry_up["dry_run"] is True
        assert dry_up["steps"] == 3

        live_up = plc.upload_ladder(["LD M1534", "OUT M1535", "END"], dry_run=False)
        assert live_up["dry_run"] is False
        assert live_up["steps"] == 3
        assert live_up["status"]["mode"] == "run"
        assert plc.read_ladder().mnemonics == ["LD M1534", "OUT M1535", "END"]

        # Restore from .bin file
        bin_path = tmp_path / "restore.bin"
        bin_path.write_bytes(bytes.fromhex("fe2d ffcd 0f00"))
        st_rest = plc.restore_program(bin_path)
        assert st_rest.mode == PlcMode.RUN
