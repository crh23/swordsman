"""HID transport: feature reports on the keyboard's vendor interface.

Each backend provides `find_vendor_interfaces(vid, pid)`, which returns paths to the vendor
collection (usage page 0xFF00) on USB interface 0, and `HIDDevice(path)` with `set_feature`
and `get_feature`. Windows is tested; Linux and macOS are EXPERIMENTAL and untested.
"""
from __future__ import annotations

import sys

from ._common import HIDError

if sys.platform == "win32":
    from .windows import HIDDevice, find_vendor_interfaces
elif sys.platform.startswith("linux"):
    from .linux import HIDDevice, find_vendor_interfaces
elif sys.platform == "darwin":
    from .macos import HIDDevice, find_vendor_interfaces
else:
    raise ImportError(f"swordsman has no HID support for {sys.platform}")

__all__ = ["HIDDevice", "HIDError", "find_vendor_interfaces"]
