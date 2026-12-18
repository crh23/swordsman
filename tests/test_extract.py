"""Tests for tools/extract_firmware.py on synthetic PE files and zips (no vendor files needed)."""
import io
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import extract_firmware as ef  # noqa: E402

RSRC_RVA, RSRC_RAW = 0x1000, 0x200


def make_pe(rtype: str, rid: int, payload: bytes, section: bytes = b".rsrc") -> bytes:
    """A minimal PE32 file with one .rsrc section holding resource (rtype, rid, lang 0x409)."""
    # Resource tree layout inside .rsrc: root dir, type dir, lang dir, name string, data entry, data.
    root, type_dir, lang_dir = 0x00, 0x18, 0x30
    name_off, data_entry = 0x48, 0x58
    data_off = 0x68
    name = rtype.encode("utf-16-le")
    rsrc = bytearray(data_off + len(payload))
    struct.pack_into("<12xHH", rsrc, root, 1, 0)       # one named entry
    struct.pack_into("<II", rsrc, root + 16, 0x80000000 | name_off, 0x80000000 | type_dir)
    struct.pack_into("<12xHH", rsrc, type_dir, 0, 1)   # one id entry
    struct.pack_into("<II", rsrc, type_dir + 16, rid, 0x80000000 | lang_dir)
    struct.pack_into("<12xHH", rsrc, lang_dir, 0, 1)
    struct.pack_into("<II", rsrc, lang_dir + 16, 0x409, data_entry)
    struct.pack_into("<H", rsrc, name_off, len(rtype))
    rsrc[name_off + 2:name_off + 2 + len(name)] = name
    struct.pack_into("<IIII", rsrc, data_entry, RSRC_RVA + data_off, len(payload), 0, 0)
    rsrc[data_off:] = payload

    pe = bytearray(RSRC_RAW)
    pe[:2] = b"MZ"
    struct.pack_into("<I", pe, 0x3C, 0x40)
    pe[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HH12xHH", pe, 0x44, 0x14C, 1, 0xE0, 0x102)   # i386, 1 section
    opt = 0x58
    struct.pack_into("<H", pe, opt, 0x10B)
    struct.pack_into("<II", pe, opt + 96 + 2 * 8, RSRC_RVA, len(rsrc))
    sec = opt + 0xE0
    pe[sec:sec + 8] = section.ljust(8, b"\0")
    struct.pack_into("<IIII", pe, sec + 8, len(rsrc), RSRC_RVA, len(rsrc), RSRC_RAW)
    return bytes(pe + rsrc)


class FindResourceTest(unittest.TestCase):
    def test_finds_named_type_numeric_id(self):
        payload = bytes(range(256)) * 4
        pe = make_pe("BIN", 136, payload)
        self.assertEqual(ef.find_resource(pe, "BIN", 136), payload)
        self.assertEqual(ef.find_resource(pe, "bin", 136), payload)

    def test_missing_resource(self):
        pe = make_pe("BIN", 135, b"x")
        with self.assertRaises(ef.PEError):
            ef.find_resource(pe, "BIN", 136)
        with self.assertRaises(ef.PEError):
            ef.find_resource(pe, "RCDATA", 136)

    def test_not_pe(self):
        with self.assertRaises(ef.PEError):
            ef.find_resource(b"hello world" * 10, "BIN", 136)

    def test_sums_file_lists_stock_images(self):
        names = set(ef.firmware.load_sums(ef.SUMS).values())
        self.assertEqual(len(names), 9)
        self.assertLessEqual({f"Pro{n}_H0.01_S2.03.bin" for n in (87, 88, 91)}, names)
        self.assertLessEqual({f"TE{n}_H0.11_S1.15.bin" for n in (87, 88, 91)}, names)
        self.assertIn("TE87_H1.00_S1.02.bin", names)

    def test_packed_updater_is_explained(self):
        pe = make_pe("ICON", 1, b"x", section=b".vmp0")
        with self.assertRaisesRegex(ef.PEError, "VMProtect"):
            ef.image_from_exe(pe)


def fake_image(version: bytes) -> bytes:
    img = bytearray(struct.pack("<II", 0x20001B20, 0xD5) + bytes(0x3F8))
    img[0x300:0x300 + len(version)] = version
    return bytes(img)


class CandidatesTest(unittest.TestCase):
    def test_zip_with_mac_bins_and_windows_updater(self):
        mac_img, win_img = fake_image(b"TE88_H0.11_S1.15_190531154245"), fake_image(b"Pro88_H0.01_S2.03")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("KeyboardFirmware.app/Contents/Resources/bm_te_88_update.bin", mac_img)
            z.writestr("__MACOSX/KeyboardFirmware.app/Contents/Resources/._bm_te_88_update.bin", b"junk")
            z.writestr("KeyboardFirmware.app/Contents/Resources/AppIcon.icns", b"icon")
            z.writestr("DrevoFirmware.exe", make_pe("BIN", 136, win_img))
            z.writestr("step2_wireless update/DREVO WIRELESS Update.exe", make_pe("BIN", 136, b"no"))
        path = Path(tempfile.mkdtemp()) / "pkg.zip"
        path.write_bytes(buf.getvalue())
        found = dict(ef.candidates(path))
        self.assertEqual(found, {"pkg.zip:KeyboardFirmware.app/Contents/Resources/bm_te_88_update.bin": mac_img,
                                 "pkg.zip:DrevoFirmware.exe": win_img})

    def test_raw_image_file(self):
        img = fake_image(b"TE87_H1.00_S1.02_191113195448")
        path = Path(tempfile.mkdtemp()) / "image"
        path.write_bytes(img)
        self.assertEqual([i for _, i in ef.candidates(path)], [img])


if __name__ == "__main__":
    unittest.main()
