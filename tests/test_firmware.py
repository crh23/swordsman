"""Tests for swordsman.firmware.

The synthetic tests need no DREVO files. The image tests run only for images you have extracted
into firmware/ (tools/extract_firmware.py) and check the analysis against firmware/NOTES.md.
"""
import struct
import unittest
from pathlib import Path

from swordsman import firmware as F

FIRMWARE_DIR = Path(__file__).resolve().parents[1] / "firmware"

# version: (effect table, Rainbow fn, worker, framebuffer, state, record, keys per row, irregular rows)
EXPECTED = {
    "Pro87_H0.01_S2.03": (0x7B20, 0x6700, 0x670C, 0x20000BA4, 0x20001624, 0x33, [16, 17, 17, 13, 13, 11], []),
    "Pro88_H0.01_S2.03": (0x7B1C, 0x66FC, 0x6708, 0x20000BA4, 0x20001628, 0x33, [16, 17, 17, 13, 14, 11], [2, 3]),
    "Pro91_H0.01_S2.03": (0x7AF0, 0x66E8, 0x66F4, 0x20000BA4, 0x20001648, 0x33, [16, 17, 17, 14, 14, 13], [1, 3]),
    "Pro91_H0.01_S1.66": (0x7A40, 0x6694, 0x66A0, 0x20000BA4, 0x20001648, 0x33, [16, 17, 17, 14, 14, 13], [1, 3]),
    "TE87_H0.11_S1.15": (0x6D24, 0x5B40, 0x5B4C, 0x20000BA8, 0x200019A0, 0x43, [16, 17, 17, 13, 13, 11], []),
    "TE88_H0.11_S1.15": (0x6D08, 0x5B24, 0x5B30, 0x20000BA8, 0x200019A4, 0x43, [16, 17, 17, 13, 14, 11], []),
    "TE91_H0.11_S1.15": (0x6CD8, 0x5B30, 0x5B3C, 0x20000BA8, 0x200019C4, 0x43, [16, 18, 17, 13, 14, 13], []),
    "TE87_H0.11_S1.12": (0x6CD4, 0x5A68, 0x5A74, 0x20000B23, 0x20001918, 0x43, [16, 17, 17, 13, 13, 11], []),
    "TE87_H1.00_S1.02": (0x6BC8, 0x5A10, 0x5A1C, 0x20000B58, 0x20001950, 0x45, [16, 17, 17, 13, 13, 11], []),
}


class VersionTests(unittest.TestCase):
    def test_pro(self):
        v = F.parse_version_string("Pro88_H0.01_S2.03")
        self.assertEqual((v.model, v.hw, v.sw, v.build, v.board), ("Pro88", "H0.01", "S2.03", None, "Pro88_H0.01"))

    def test_te_with_build_stamp(self):
        v = F.find_version(b"\x00\x01TE87_H1.00_S1.02_191113195448\x00")
        self.assertEqual((v.board, v.sw, v.build), ("TE87_H1.00", "S1.02", "191113195448"))

    def test_none(self):
        self.assertIsNone(F.parse_version_string("garbage"))


class VectorTests(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(F.vector_problems(struct.pack("<II", 0x20001B20, 0xD5) + bytes(0x200)), [])

    def test_problems(self):
        self.assertTrue(F.vector_problems(struct.pack("<II", 0x10000000, 0xD5) + bytes(0x200)))  # SP not in SRAM
        self.assertTrue(F.vector_problems(struct.pack("<II", 0x20001B20, 0xD4) + bytes(0x200)))  # not Thumb
        self.assertTrue(F.vector_problems(struct.pack("<II", 0x20001B20, 0xD5) + bytes(0x8000)))  # too big
        self.assertTrue(F.vector_problems(b"\x00" * 16))


class DecompressTests(unittest.TestCase):
    def test_literals_zero_runs_and_back_references(self):
        # token 0x14: 4-1=3 literals, then a zero run of 1
        # token 0x2B: 3-1=2 literals, then a back-reference (bit 3) of 2+2=4 bytes, 2 bytes back
        # token 0x01 + ext 0x05: lit field 1 = no literals, run 0 -> run length from next byte (5 zeros)
        data = bytes([0x14, 0xAA, 0xBB, 0xCC, 0x2B, 0x11, 0x22, 0x02, 0x01, 0x05])
        self.assertEqual(F.decompress1(data, 0, 15),
                         bytes([0xAA, 0xBB, 0xCC, 0x00, 0x11, 0x22, 0x11, 0x22, 0x11, 0x22, 0, 0, 0, 0, 0]))


class ImageTests(unittest.TestCase):
    def test_extracted_images(self):
        tested = 0
        for name, (effects, rainbow, worker, fb, state, record, per_row, irregular) in EXPECTED.items():
            path = FIRMWARE_DIR / f"{name}.bin"
            if not path.exists():
                continue
            with self.subTest(name):
                a = F.analyse(path.read_bytes())
                self.assertTrue(a.version.text.startswith(name))
                self.assertEqual(a.effect_table, effects)
                self.assertEqual(a.init_table, effects - 36)
                self.assertEqual(a.effect_fns[F.RAINBOW], rainbow)
                self.assertEqual(struct.unpack_from("<I", path.read_bytes(), a.rainbow_entry)[0], rainbow | 1)
                self.assertEqual(a.rainbow_worker, worker)
                self.assertEqual(a.framebuffer, fb)
                self.assertEqual((a.profile_state, a.profile_record_size), (state, record))
                self.assertEqual([len(r) for r in a.rows], per_row)
                self.assertEqual(a.key_count, sum(per_row))
                self.assertEqual([int(n.split()[1]) for n in a.notes], irregular)
                self.assertEqual(struct.unpack_from("<3I", path.read_bytes(), a.spi_profile_sectors)[:2],
                                 (0x1FD000, 0x1FC000))
                tested += 1
        if not tested:
            self.skipTest("no stock images in firmware/ (run tools/extract_firmware.py)")


if __name__ == "__main__":
    unittest.main()
