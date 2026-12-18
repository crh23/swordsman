"""Offline tests for the HID backends' OS-neutral parts (descriptor, sysfs, paths)."""
import sys
import tempfile
import unittest
from pathlib import Path

from swordsman import hid
from swordsman.hid import _common, linux, macos

# Keyboard collection, then a vendor collection with report ID 5 and a long item between.
DESCRIPTOR = bytes.fromhex(
    "05 01 09 06 a1 01 05 07 19 e0 29 e7 15 00 25 01 75 01 95 08 81 02 c0"
    "fe 02 00 aa bb"
    "06 00 ff 09 01 a1 01 85 05 15 00 26 ff 00 75 08 95 07 b1 02 c0"
)


class DescriptorTests(unittest.TestCase):
    def test_usage_pages(self):
        self.assertEqual(_common.usage_pages(DESCRIPTOR), {0x01, 0x07, 0xFF00})

    def test_truncated(self):
        self.assertEqual(_common.usage_pages(b"\x06\x00"), {0})


class LinuxTests(unittest.TestCase):
    def test_ioctl_numbers(self):
        # values from linux/hidraw.h on x86-64
        self.assertEqual(linux.hidiocsfeature(8), 0xC0084806)
        self.assertEqual(linux.hidiocgfeature(8), 0xC0084807)

    def test_matches(self):
        ev = linux.parse_uevent("DRIVER=hid-generic\nHID_ID=0003:00001A2C:0000B58E\n"
                                "HID_PHYS=usb-0000:00:14.0-3/input0\n")
        self.assertTrue(linux.matches(ev, 0x1A2C, 0xB58E))
        self.assertFalse(linux.matches(ev, 0x1A2C, 0xB57E))
        ev["HID_PHYS"] = "usb-0000:00:14.0-3/input1"
        self.assertFalse(linux.matches(ev, 0x1A2C, 0xB58E))
        self.assertFalse(linux.matches({"HID_ID": "junk"}, 0x1A2C, 0xB58E))

    def test_find_in_sysfs(self):
        nodes = {
            "hidraw0": ("0003:00001A2C:0000B58E", "input0", DESCRIPTOR),   # the one
            "hidraw1": ("0003:00001A2C:0000B58E", "input1", DESCRIPTOR),   # wrong interface
            "hidraw2": ("0003:0000046D:0000C52B", "input0", DESCRIPTOR),   # other vendor
            "hidraw3": ("0003:00001A2C:0000B58E", "input0", DESCRIPTOR[:23]),  # no vendor page
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, (hid_id, iface, desc) in nodes.items():
                dev = root / name / "device"
                dev.mkdir(parents=True)
                (dev / "uevent").write_text(f"HID_ID={hid_id}\nHID_PHYS=usb-1-2/{iface}\n")
                (dev / "report_descriptor").write_bytes(desc)
            (root / "hidraw9").mkdir()  # no device files: skipped
            self.assertEqual(linux.find_vendor_interfaces(0x1A2C, 0xB58E, root), ["/dev/hidraw0"])
            self.assertEqual(linux.find_vendor_interfaces(0x1A2C, 0xB58E, root / "missing"), [])
            self.assertEqual(linux.find_paths(0x1A2C, 0xB58E, root),
                             ["/dev/hidraw0", "/dev/hidraw1", "/dev/hidraw3"])


class MacTests(unittest.TestCase):
    def test_parse_path(self):
        self.assertEqual(macos.parse_path("DevSrvsID:4294968831"), 4294968831)
        with self.assertRaises(hid.HIDError):
            macos.parse_path("/dev/hidraw0")


class BackendTests(unittest.TestCase):
    def test_platform_backend(self):
        expected = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
        self.assertEqual(hid.find_vendor_interfaces.__module__, f"swordsman.hid.{expected}")
        self.assertEqual(hid.InterruptDevice.__module__, f"swordsman.hid.{expected}")


if __name__ == "__main__":
    unittest.main()
