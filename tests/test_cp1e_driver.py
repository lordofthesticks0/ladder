"""End-to-end tests for OmronCP1EDriver using a mock PlcTransport."""

import pytest

from openplc.core.driver import PlcProtocolError, PlcTransport
from openplc.core.models import PlcMode
from openplc.drivers.omron.cp1e import OmronCP1EDriver
from openplc.drivers.omron.fins import FinsHeader
from openplc.drivers.omron.usb_framing import OmronToolbusFraming


class MockCp1eTransport(PlcTransport):
    """In-memory mock transport simulating an Omron CP1E-E20SDR-A over Toolbus 0xAB framing."""

    def __init__(self) -> None:
        self._open = False
        self.framing = OmronToolbusFraming(
            name="toolbus_p2_sum_all",
            length_offset=2,
            checksum_mode="sum16_be_all",
        )
        self.dm: dict[int, int] = {0: 0x002A, 1: 0x1234}
        self.cio_bits: dict[tuple[int, int], bool] = {(100, 0): True}

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    def exchange(self, payload: bytes, timeout_ms: int = 2000, read_size: int = 512) -> bytes:
        fins = self.framing.unwrap(payload)
        hdr = FinsHeader.from_bytes(fins[:10])
        resp_hdr = FinsHeader(icf=0xC0, sid=hdr.sid).to_bytes()
        mrc, src = fins[10], fins[11]

        if (mrc, src) == (0x05, 0x01):
            body = b"CP1E-E20SDR-A       " + b"V1.20               "
            return self.framing.wrap(resp_hdr + bytes([0x05, 0x01, 0x00, 0x00]) + body)

        if (mrc, src) == (0x06, 0x01):
            return self.framing.wrap(resp_hdr + bytes([0x06, 0x01, 0x00, 0x00, 0x01, 0x04]))

        if (mrc, src) == (0x01, 0x01):
            area = fins[12]
            addr = (fins[13] << 8) | fins[14]
            bit = fins[15]
            count = (fins[16] << 8) | fins[17]
            if area == 0x82:
                words = b"".join(self.dm.get(addr + i, 0).to_bytes(2, "big") for i in range(count))
                return self.framing.wrap(resp_hdr + bytes([0x01, 0x01, 0x00, 0x00]) + words)
            if area == 0x30:
                val = 1 if self.cio_bits.get((addr, bit), False) else 0
                return self.framing.wrap(resp_hdr + bytes([0x01, 0x01, 0x00, 0x00, val]))

        if (mrc, src) == (0x01, 0x02):
            area = fins[12]
            addr = (fins[13] << 8) | fins[14]
            bit = fins[15]
            count = (fins[16] << 8) | fins[17]
            if area == 0x82:
                data = fins[18:]
                for i in range(count):
                    self.dm[addr + i] = (data[i * 2] << 8) | data[i * 2 + 1]
                return self.framing.wrap(resp_hdr + bytes([0x01, 0x02, 0x00, 0x00]))
            if area == 0x30:
                self.cio_bits[(addr, bit)] = bool(fins[18] & 0x01)
                return self.framing.wrap(resp_hdr + bytes([0x01, 0x02, 0x00, 0x00]))

        return self.framing.wrap(resp_hdr + bytes([mrc, src, 0x04, 0x01]))


def test_cp1e_driver_info_status_and_memory() -> None:
    transport = MockCp1eTransport()
    with OmronCP1EDriver(transport=transport) as plc:
        info = plc.get_info()
        assert info.model == "CP1E-E20SDR-A"
        assert info.firmware_version == "V1.20"

        status = plc.get_status()
        assert status.mode == PlcMode.RUN

        read_res = plc.read_memory("DM", 0, count=2)
        assert read_res.values == [42, 0x1234]
        assert read_res.hex_values == ["0x002A", "0x1234"]

        dry = plc.write_memory("DM", 5, [0xBEEF], dry_run=True)
        assert dry.dry_run is True
        assert dry.acknowledged is False
        assert 5 not in transport.dm

        write_res = plc.write_memory("DM", 5, [0xBEEF], dry_run=False)
        assert write_res.acknowledged is True
        assert plc.read_memory("DM", 5, count=1).values == [0xBEEF]

        assert plc.read_bit("CIO", 100, 0) is True
        plc.write_bit("CIO", 100, 1, True)
        assert plc.read_bit("CIO", 100, 1) is True


def test_cp1e_driver_rejects_out_of_bounds_memory() -> None:
    transport = MockCp1eTransport()
    with OmronCP1EDriver(transport=transport) as plc:
        with pytest.raises(PlcProtocolError, match="out of range"):
            plc.read_memory("DM", 9999)
