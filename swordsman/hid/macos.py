"""macOS HID transport over IOKit (ctypes only, no third-party deps).

EXPERIMENTAL: written from Apple's IOHIDDevice API, not yet tested with a keyboard.

macOS gives each USB HID interface one IOHIDDevice. The vendor collection (usage page 0xFF00)
shares interface 0 with the keyboard itself, so macOS treats opening it like reading keystrokes:
the first run asks for Input Monitoring permission for the app running swordsman (Terminal,
iTerm, ...). Paths are "DevSrvsID:<registry entry id>", the same form hidapi uses.
"""
from __future__ import annotations

import ctypes
from ctypes import byref, c_int32, c_long, c_uint32, c_uint64, c_void_p

from ._common import HIDError

VENDOR_USAGE_PAGE = 0xFF00
_REPORT_FEATURE = 2            # kIOHIDReportTypeFeature
_NUMBER_SINT32 = 3             # kCFNumberSInt32Type
_UTF8 = 0x08000100             # kCFStringEncodingUTF8
_NOT_PERMITTED = 0xE00002E2    # kIOReturnNotPermitted
_PATH_PREFIX = "DevSrvsID:"

_iokit = _cf = None


def _load() -> None:
    """Load the frameworks on first use, so this module imports on any OS."""
    global _iokit, _cf
    if _iokit is not None:
        return
    iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    sigs = [
        (cf.CFStringCreateWithCString, c_void_p, [c_void_p, ctypes.c_char_p, c_uint32]),
        (cf.CFNumberGetValue, ctypes.c_bool, [c_void_p, c_long, c_void_p]),
        (cf.CFGetTypeID, c_long, [c_void_p]),
        (cf.CFNumberGetTypeID, c_long, []),
        (cf.CFArrayGetTypeID, c_long, []),
        (cf.CFArrayGetCount, c_long, [c_void_p]),
        (cf.CFArrayGetValueAtIndex, c_void_p, [c_void_p, c_long]),
        (cf.CFDictionaryGetValue, c_void_p, [c_void_p, c_void_p]),
        (cf.CFSetGetCount, c_long, [c_void_p]),
        (cf.CFSetGetValues, None, [c_void_p, c_void_p]),
        (cf.CFRelease, None, [c_void_p]),
        (iokit.IOHIDManagerCreate, c_void_p, [c_void_p, c_uint32]),
        (iokit.IOHIDManagerSetDeviceMatching, None, [c_void_p, c_void_p]),
        (iokit.IOHIDManagerCopyDevices, c_void_p, [c_void_p]),
        (iokit.IOHIDDeviceGetProperty, c_void_p, [c_void_p, c_void_p]),
        (iokit.IOHIDDeviceGetService, c_uint32, [c_void_p]),
        (iokit.IORegistryEntryGetRegistryEntryID, c_int32, [c_uint32, ctypes.POINTER(c_uint64)]),
        (iokit.IORegistryEntryIDMatching, c_void_p, [c_uint64]),
        (iokit.IOServiceGetMatchingService, c_uint32, [c_uint32, c_void_p]),
        (iokit.IOObjectRelease, c_int32, [c_uint32]),
        (iokit.IOHIDDeviceCreate, c_void_p, [c_void_p, c_uint32]),
        (iokit.IOHIDDeviceOpen, c_int32, [c_void_p, c_uint32]),
        (iokit.IOHIDDeviceClose, c_int32, [c_void_p, c_uint32]),
        (iokit.IOHIDDeviceSetReport, c_int32, [c_void_p, c_uint32, c_long, c_void_p, c_long]),
        (iokit.IOHIDDeviceGetReport, c_int32,
         [c_void_p, c_uint32, c_long, c_void_p, ctypes.POINTER(c_long)]),
    ]
    for fn, restype, argtypes in sigs:
        fn.restype, fn.argtypes = restype, argtypes
    _iokit, _cf = iokit, cf


def _cfstr(text: str) -> int:
    return _cf.CFStringCreateWithCString(None, text.encode(), _UTF8)


def _number(ref) -> int | None:
    if not ref or _cf.CFGetTypeID(ref) != _cf.CFNumberGetTypeID():
        return None
    out = c_int32()
    _cf.CFNumberGetValue(ref, _NUMBER_SINT32, byref(out))
    return out.value


def _int_property(dev, key: str) -> int | None:
    k = _cfstr(key)
    try:
        return _number(_iokit.IOHIDDeviceGetProperty(dev, k))
    finally:
        _cf.CFRelease(k)


def _usage_pages(dev) -> set[int]:
    """Usage pages of every top-level collection (DeviceUsagePairs)."""
    pages: set[int] = set()
    key, page_key = _cfstr("DeviceUsagePairs"), _cfstr("DeviceUsagePage")
    try:
        pairs = _iokit.IOHIDDeviceGetProperty(dev, key)
        if pairs and _cf.CFGetTypeID(pairs) == _cf.CFArrayGetTypeID():
            for i in range(_cf.CFArrayGetCount(pairs)):
                page = _number(_cf.CFDictionaryGetValue(_cf.CFArrayGetValueAtIndex(pairs, i), page_key))
                if page is not None:
                    pages.add(page)
    finally:
        _cf.CFRelease(key)
        _cf.CFRelease(page_key)
    primary = _int_property(dev, "PrimaryUsagePage")
    if primary is not None:
        pages.add(primary)
    return pages


def find_vendor_interfaces(vid: int, pid: int) -> list[str]:
    _load()
    found = []
    manager = _iokit.IOHIDManagerCreate(None, 0)
    if not manager:
        return found
    try:
        _iokit.IOHIDManagerSetDeviceMatching(manager, None)
        devices = _iokit.IOHIDManagerCopyDevices(manager)
        if not devices:
            return found
        try:
            n = _cf.CFSetGetCount(devices)
            refs = (c_void_p * n)()
            _cf.CFSetGetValues(devices, refs)
            for dev in refs:
                if _int_property(dev, "VendorID") != vid or _int_property(dev, "ProductID") != pid:
                    continue
                if VENDOR_USAGE_PAGE not in _usage_pages(dev):
                    continue
                entry = c_uint64()
                if _iokit.IORegistryEntryGetRegistryEntryID(_iokit.IOHIDDeviceGetService(dev), byref(entry)) == 0:
                    found.append(f"{_PATH_PREFIX}{entry.value}")
        finally:
            _cf.CFRelease(devices)
    finally:
        _cf.CFRelease(manager)
    return found


def parse_path(path: str) -> int:
    if not path.startswith(_PATH_PREFIX):
        raise HIDError(0, f"not a macOS HID path: {path}")
    return int(path[len(_PATH_PREFIX):])


class HIDDevice:
    """An IOHIDDevice opened for feature-report I/O."""

    def __init__(self, path: str):
        _load()
        self.path = path
        self._dev = None
        service = _iokit.IOServiceGetMatchingService(0, _iokit.IORegistryEntryIDMatching(parse_path(path)))
        if not service:
            raise HIDError(0, f"device {path} is gone")
        try:
            dev = _iokit.IOHIDDeviceCreate(None, service)
        finally:
            _iokit.IOObjectRelease(service)
        if not dev:
            raise HIDError(0, f"cannot create a HID device for {path}")
        ret = _iokit.IOHIDDeviceOpen(dev, 0) & 0xFFFFFFFF
        if ret:
            _cf.CFRelease(dev)
            if ret == _NOT_PERMITTED:
                raise HIDError(ret, "macOS refused access to the keyboard: allow Input Monitoring for "
                                    "this terminal app in System Settings > Privacy & Security")
            raise HIDError(ret, f"IOHIDDeviceOpen failed ({ret:#010x})")
        self._dev = dev
        self.usage_page = VENDOR_USAGE_PAGE  # find_vendor_interfaces only returns such devices

    def close(self) -> None:
        if self._dev:
            _iokit.IOHIDDeviceClose(self._dev, 0)
            _cf.CFRelease(self._dev)
            self._dev = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def set_feature(self, data: bytes) -> None:
        buf = ctypes.create_string_buffer(bytes(data), len(data))  # byte 0 is the report ID
        ret = _iokit.IOHIDDeviceSetReport(self._dev, _REPORT_FEATURE, data[0], buf, len(data)) & 0xFFFFFFFF
        if ret:
            raise HIDError(ret, f"IOHIDDeviceSetReport failed ({ret:#010x}) for {bytes(data).hex(' ')}")

    def get_feature(self, report_id: int, length: int, prefill: bytes | None = None) -> bytes:
        init = bytearray(length)
        if prefill:
            init[:len(prefill)] = prefill[:length]
        init[0] = report_id
        buf = ctypes.create_string_buffer(bytes(init), length)
        n = c_long(length)
        ret = _iokit.IOHIDDeviceGetReport(self._dev, _REPORT_FEATURE, report_id, buf, byref(n)) & 0xFFFFFFFF
        if ret:
            raise HIDError(ret, f"IOHIDDeviceGetReport failed ({ret:#010x})")
        return buf.raw[:length]
