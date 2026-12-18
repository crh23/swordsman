"""Linux HID transport over hidraw (no third-party deps).

EXPERIMENTAL: written from the kernel's hidraw interface, not yet tested with a keyboard.

Linux gives each USB HID interface one /dev/hidrawN node covering all its collections, so the
vendor collection is reached through interface 0's node with report ID 5, as on Windows.
Opening the node needs read/write access: see the udev rule in the README.
"""
from __future__ import annotations

import os
from pathlib import Path

from ._common import HIDError, usage_pages

SYSFS_HIDRAW = Path("/sys/class/hidraw")
VENDOR_USAGE_PAGE = 0xFF00

# linux/hidraw.h: _IOC(_IOC_WRITE|_IOC_READ, 'H', nr, len). This is the generic _IOC layout
# (x86, ARM, RISC-V); a few architectures such as PowerPC and MIPS lay it out differently.
_IOC_READ_WRITE = 3


def _ioc(nr: int, size: int) -> int:
    return (_IOC_READ_WRITE << 30) | (size << 16) | (ord("H") << 8) | nr


def hidiocsfeature(size: int) -> int:
    return _ioc(0x06, size)


def hidiocgfeature(size: int) -> int:
    return _ioc(0x07, size)


def parse_uevent(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key] = value
    return out


def matches(uevent: dict[str, str], vid: int, pid: int, interface: int | None = 0) -> bool:
    """HID_ID is bus:vendor:product in hex, e.g. 0003:00001A2C:0000B58E;
    HID_PHYS ends in /inputN, the USB interface number. interface=None accepts any."""
    parts = uevent.get("HID_ID", "").split(":")
    if len(parts) != 3:
        return False
    try:
        if int(parts[1], 16) != vid or int(parts[2], 16) != pid:
            return False
    except ValueError:
        return False
    return interface is None or uevent.get("HID_PHYS", "").endswith(f"/input{interface}")


def _nodes(vid: int, pid: int, interface: int | None, root: Path):
    """(hidraw name, sysfs device dir) for each matching node."""
    if not root.is_dir():
        return
    for node in sorted(root.iterdir()):
        dev = node / "device"
        try:
            if matches(parse_uevent((dev / "uevent").read_text()), vid, pid, interface):
                yield node.name, dev
        except OSError:
            continue


def find_vendor_interfaces(vid: int, pid: int, root: Path = SYSFS_HIDRAW) -> list[str]:
    """/dev/hidrawN paths for interface 0 of vid:pid whose descriptor has the vendor page."""
    found = []
    for name, dev in _nodes(vid, pid, 0, root):
        try:
            if VENDOR_USAGE_PAGE in usage_pages((dev / "report_descriptor").read_bytes()):
                found.append(f"/dev/{name}")
        except OSError:
            continue
    return found


def find_paths(vid: int, pid: int, root: Path = SYSFS_HIDRAW) -> list[str]:
    """/dev/hidrawN paths for every HID interface of vid:pid."""
    return [f"/dev/{name}" for name, _ in _nodes(vid, pid, None, root)]


def _open(path: str) -> int:
    try:
        return os.open(path, os.O_RDWR)
    except PermissionError as e:
        raise HIDError(e.errno, f"no permission to open {path}; install the udev rule "
                                "from the README, or run with sudo") from e
    except OSError as e:
        raise HIDError(e.errno, f"cannot open {path}: {e.strerror}") from e


class HIDDevice:
    """A hidraw node opened for feature-report I/O."""

    def __init__(self, path: str):
        import fcntl  # Unix only; imported here so the parsers above load anywhere

        self._ioctl = fcntl.ioctl
        self.path = path
        self._fd = _open(path)
        self.usage_page = VENDOR_USAGE_PAGE  # find_vendor_interfaces only returns such nodes

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def set_feature(self, data: bytes) -> None:
        buf = bytearray(data)  # byte 0 is the report ID
        try:
            self._ioctl(self._fd, hidiocsfeature(len(buf)), buf, True)
        except OSError as e:
            raise HIDError(e.errno, f"HIDIOCSFEATURE failed for {bytes(data).hex(' ')}") from e

    def get_feature(self, report_id: int, length: int, prefill: bytes | None = None) -> bytes:
        buf = bytearray(length)
        if prefill:
            buf[:len(prefill)] = prefill[:length]
        buf[0] = report_id
        try:
            self._ioctl(self._fd, hidiocgfeature(length), buf, True)
        except OSError as e:
            raise HIDError(e.errno, "HIDIOCGFEATURE failed") from e
        return bytes(buf)


class InterruptDevice:
    """A hidraw node for unnumbered interrupt reports (the ISP bootloader)."""

    def __init__(self, path: str):
        self.path = path
        self._fd = _open(path)

    def write(self, packet: bytes, timeout_ms: int = 500) -> None:
        # Byte 0 is the report ID; for 0 the kernel drops it and sends the rest.
        try:
            os.write(self._fd, b"\x00" + bytes(packet))
        except OSError as e:
            raise HIDError(e.errno, "HID write failed") from e

    def read(self, timeout_ms: int = 500) -> bytes:
        """One input report, without a report ID byte (unnumbered reports have none)."""
        import select

        ready, _, _ = select.select([self._fd], [], [], timeout_ms / 1000)
        if not ready:
            raise TimeoutError
        try:
            return os.read(self._fd, 4096)
        except OSError as e:
            raise HIDError(e.errno, "HID read failed") from e

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
