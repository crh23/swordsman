"""Offline tests for the ISP client (against a simulated LDROM) and the flasher's image checks.

The simulator follows Nuvoton's NUC121 ISP_HID sample (ISP_USER.c ParseCmd) closely enough to
check packet layout, index handling, erase and program, and the final flash checksum.
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

if sys.platform != "win32":
    raise unittest.SkipTest("the ISP flasher is Windows only")

from swordsman import firmware, isp  # noqa: E402
import isp_flash  # noqa: E402


class FakeLdrom:
    """Device side of the protocol (ParseCmd), with 32 KB of flash."""

    def __init__(self, config0=0xF78FFF7F):
        self.flash = bytearray(b"\xff" * 0x8000)
        self.config0, self.packno, self.gcmd = config0, 1, 0
        self.start = self.total = self.start_bak = self.total_bak = 0
        self.pending = None
        self.ran_aprom = False
        self.out_len = self.in_len = 65

    def write(self, packet: bytes, timeout_ms=0):
        buf = bytearray(packet)
        lcmd = struct.unpack_from("<I", buf, 0)[0]
        resp = bytearray(64)
        struct.pack_into("<I", resp, 8, self.config0)
        src, srclen = 8, 56
        if lcmd == isp.CMD_SYNC_PACKNO:
            self.packno = struct.unpack_from("<I", buf, src)[0]
        if lcmd:
            self.gcmd = lcmd
        if lcmd == isp.CMD_RUN_APROM:
            self.ran_aprom = True
            return
        if lcmd == isp.CMD_CONNECT:
            self.packno = 1
        elif lcmd == isp.CMD_GET_DEVICEID:
            struct.pack_into("<I", resp, 8, 0x00012105)
        elif lcmd == isp.CMD_GET_FWVER:
            resp[8] = 0x31
        elif lcmd == isp.CMD_READ_CONFIG:
            struct.pack_into("<II", resp, 8, self.config0, 0x7C00)
        if lcmd == isp.CMD_UPDATE_APROM:
            self.flash[:] = b"\xff" * 0x8000                       # EraseAP
            self.start, self.total = 0, struct.unpack_from("<I", buf, src + 4)[0]
            src, srclen = src + 8, srclen - 8
            self.start_bak, self.total_bak = self.start, self.total
        if lcmd in (isp.CMD_UPDATE_APROM, 0) and self.gcmd == isp.CMD_UPDATE_APROM:
            n = min(srclen, self.total)
            self.total -= n
            self.flash[self.start:self.start + n] = buf[src:src + n]
            buf[src:src + n] = self.flash[self.start:self.start + n]  # read-back into the packet
            self.start += n
            if self.total == 0:
                struct.pack_into("<H", resp, 8, sum(self.flash[self.start_bak:self.start_bak + self.total_bak]) & 0xFFFF)
        struct.pack_into("<H", resp, 0, sum(buf) & 0xFFFF)
        self.packno += 1
        struct.pack_into("<I", resp, 4, self.packno)
        self.packno += 1
        self.pending = bytes(resp)

    def read(self, timeout_ms=0):
        r, self.pending = self.pending, None
        if r is None:
            raise TimeoutError
        return r


class IspTests(unittest.TestCase):
    def test_read_only_session_refuses_writes(self):
        s = isp.IspSession(FakeLdrom())
        with self.assertRaises(PermissionError):
            s.update_aprom(b"\x00" * 64)
        for cmd in (isp.CMD_UPDATE_APROM, 0x00, 0xA1, 0xA3, 0xAC, 0xAD, 0xC3):
            with self.assertRaises(PermissionError):
                isp.build_packet(cmd, 1)

    def test_info(self):
        s = isp.IspSession(FakeLdrom())
        s.connect()
        self.assertEqual(s.info(), {"loader_version": 0x31, "device_id": 0x00012105,
                                    "config0": 0xF78FFF7F, "config1": 0x7C00})

    def test_odd_length_image(self):
        img = bytes(range(256)) * 3 + b"\x01\x02\x03\x04"      # 772 bytes: partial last packet
        dev = FakeLdrom()
        s = isp.IspSession(dev, allow_write=True)
        s.connect()
        self.assertEqual(s.update_aprom(img), isp.checksum(img))
        self.assertEqual(bytes(dev.flash[:len(img)]), img)

    def test_full_size_image_round_trip(self):
        img = fake_image(0x7FB8)
        dev = FakeLdrom()
        s = isp.IspSession(dev, allow_write=True)
        s.connect()
        self.assertEqual(s.update_aprom(img), isp.checksum(img))
        self.assertEqual(bytes(dev.flash[:len(img)]), img)
        self.assertEqual(set(dev.flash[len(img):]), {0xFF})
        s.run_aprom()
        self.assertTrue(dev.ran_aprom)


def fake_image(size: int = 0x400, version: bytes = b"TE88_H0.11_S1.15_190531154245") -> bytes:
    """Not real firmware: valid vectors, filler, and a version string near the end."""
    img = bytearray(struct.pack("<II", 0x20001D60, 0x181) + bytes(range(256)) * (size // 256 + 1))[:size]
    img[size - 0x40:size - 0x40 + len(version)] = version
    return bytes(img)


class FlashCheckTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.stock = fake_image()
        (self.dir / "TE88_H0.11_S1.15.bin").write_bytes(self.stock)
        import hashlib
        self.sums = {hashlib.sha256(self.stock).hexdigest(): "TE88_H0.11_S1.15.bin"}

    def test_stock_image(self):
        info = isp_flash.inspect_image(self.stock, self.sums, self.dir)
        self.assertEqual(info["stock"], "TE88_H0.11_S1.15.bin")
        self.assertEqual(isp_flash.check_image(self.stock, info, allow_modified=False), [])

    def test_modified_image_needs_flag_and_lists_changes(self):
        mod = bytearray(self.stock)
        mod[0x100:0x102] = b"\x00\x00"
        mod += b"\x70\x47\x00\xbf"
        info = isp_flash.inspect_image(bytes(mod), self.sums, self.dir)
        self.assertIsNone(info["stock"])
        self.assertEqual(info["base"].name, "TE88_H0.11_S1.15.bin")
        self.assertEqual(info["ranges"], [(0x100, 0x102), (0x400, 0x404)])
        self.assertTrue(isp_flash.check_image(bytes(mod), info, allow_modified=False))
        self.assertEqual(isp_flash.check_image(bytes(mod), info, allow_modified=True), [])

    def test_bad_images(self):
        for img in (b"\x00" * 64, self.stock + b"\x00" * 0x8000, fake_image(version=b"nothing here")):
            info = isp_flash.inspect_image(img, self.sums, self.dir)
            self.assertTrue(isp_flash.check_image(img, info, allow_modified=True))

    def test_board_match(self):
        v = firmware.find_version(self.stock)
        self.assertIsNone(isp_flash.board_problem(v, "TE88_H0.11_S1.15_190531154245"))
        self.assertIsNone(isp_flash.board_problem(v, "TE88_H0.11_S1.20"))         # other version, same board
        self.assertIn("TE87_H1.00", isp_flash.board_problem(firmware.parse_version_string("TE87_H0.11_S1.15"),
                                                            "TE87_H1.00_S1.02_191113195448"))
        self.assertIn("Pro87", isp_flash.board_problem(v, "Pro87_H0.01_S2.03"))
        self.assertIn("--no-board-check", isp_flash.board_problem(v, None))

    def test_stock_name_drops_build_stamp(self):
        v = firmware.parse_version_string("TE87_H1.00_S1.02_191113195448")
        self.assertEqual(isp_flash.stock_name_for(v), "TE87_H1.00_S1.02.bin")


if __name__ == "__main__":
    unittest.main()
