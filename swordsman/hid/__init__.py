"""HID transport: feature reports on the keyboard's vendor interface.

Each backend provides:
- `find_vendor_interfaces(vid, pid)`: paths to the vendor collection (usage page 0xFF00) on USB
  interface 0, opened with `HIDDevice(path)` for `set_feature` / `get_feature`.
- `find_paths(vid, pid)`: paths to every HID interface of a device, opened with
  `InterruptDevice(path)` for `write` / `read` of unnumbered interrupt reports (the ISP
  bootloader).
Windows is tested; Linux and macOS are EXPERIMENTAL and untested.
"""
from __future__ import annotations

import sys

from ._common import HIDError

if sys.platform == "win32":
    from .windows import HIDDevice, InterruptDevice, find_paths, find_vendor_interfaces
elif sys.platform.startswith("linux"):
    from .linux import HIDDevice, InterruptDevice, find_paths, find_vendor_interfaces
elif sys.platform == "darwin":
    from .macos import HIDDevice, InterruptDevice, find_paths, find_vendor_interfaces
else:
    raise ImportError(f"swordsman has no HID support for {sys.platform}")

__all__ = ["HIDDevice", "HIDError", "InterruptDevice", "find_paths", "find_vendor_interfaces"]
