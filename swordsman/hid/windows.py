"""Windows HID transport (ctypes only, no third-party deps)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from ._common import HIDError

_hid = ctypes.WinDLL("hid")
_setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_RW = 0x3
OPEN_EXISTING = 3
INVALID_HANDLE = ctypes.c_void_p(-1).value
DIGCF_PRESENT_INTERFACE = 0x12


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wt.DWORD), ("d2", wt.WORD), ("d3", wt.WORD), ("d4", ctypes.c_ubyte * 8)]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("guid", _GUID), ("flags", wt.DWORD), ("rsv", ctypes.c_void_p)]


class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wt.USHORT), ("UsagePage", wt.USHORT),
        ("InputReportByteLength", wt.USHORT), ("OutputReportByteLength", wt.USHORT),
        ("FeatureReportByteLength", wt.USHORT), ("Reserved", wt.USHORT * 17),
        ("rest", wt.USHORT * 10),
    ]


_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_GUID), wt.DWORD, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA)]
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
_k32.CreateFileW.restype = ctypes.c_void_p
_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
_k32.CloseHandle.argtypes = [ctypes.c_void_p]
_hid.HidD_SetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.ULONG]
_hid.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.ULONG]
_hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]


def enumerate_paths(vid: int, pid: int) -> list[str]:
    """Return HID interface paths matching vid/pid."""
    guid = _GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(guid))
    info = _setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT_INTERFACE)
    paths = []
    try:
        i = 0
        while True:
            data = _SP_DEVICE_INTERFACE_DATA()
            data.cbSize = ctypes.sizeof(data)
            if not _setupapi.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(guid), i, ctypes.byref(data)):
                break
            i += 1
            need = wt.DWORD()
            _setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(data), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(need.value)
            ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(data), buf, need, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if f"vid_{vid:04x}&pid_{pid:04x}" in path.lower():
                paths.append(path)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(info)
    return paths


def find_vendor_interfaces(vid: int, pid: int) -> list[str]:
    """Paths to the vendor collection: interface 0, top-level collection 4."""
    return [p for p in enumerate_paths(vid, pid) if "mi_00" in p.lower() and "col04" in p.lower()]


class HIDDevice:
    """A HID interface opened for feature-report I/O."""

    def __init__(self, path: str):
        self.path = path
        h = _k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_RW, None, OPEN_EXISTING, 0, None)
        if h in (None, INVALID_HANDLE):
            raise HIDError(ctypes.get_last_error(), f"cannot open {path}")
        self._h = h
        pp = ctypes.c_void_p()
        caps = _HIDP_CAPS()
        if _hid.HidD_GetPreparsedData(self._h, ctypes.byref(pp)):
            _hid.HidP_GetCaps(pp, ctypes.byref(caps))
            _hid.HidD_FreePreparsedData(pp)
        self.usage_page = caps.UsagePage
        self.usage = caps.Usage
        self.feature_len = caps.FeatureReportByteLength

    def close(self) -> None:
        if self._h:
            _k32.CloseHandle(self._h)
            self._h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def set_feature(self, data: bytes) -> None:
        buf = ctypes.create_string_buffer(bytes(data), len(data))
        if not _hid.HidD_SetFeature(self._h, buf, len(data)):
            raise HIDError(ctypes.get_last_error(), f"HidD_SetFeature failed for {bytes(data).hex(' ')}")

    def get_feature(self, report_id: int, length: int, prefill: bytes | None = None) -> bytes:
        init = bytearray(length)
        if prefill:
            init[: len(prefill)] = prefill[:length]
        init[0] = report_id
        buf = ctypes.create_string_buffer(bytes(init), length)
        if not _hid.HidD_GetFeature(self._h, buf, length):
            raise HIDError(ctypes.get_last_error(), "HidD_GetFeature failed")
        return buf.raw[:length]


find_paths = enumerate_paths


# --- interrupt reports (overlapped I/O), used by the ISP flasher -------------------------------
FILE_FLAG_OVERLAPPED = 0x40000000
WAIT_OBJECT_0, ERROR_IO_PENDING = 0, 997


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                ("Offset", wt.DWORD), ("OffsetHigh", wt.DWORD), ("hEvent", wt.HANDLE)]


_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
_k32.CreateFileW.restype = ctypes.c_void_p
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
_k32.CreateEventW.restype = wt.HANDLE
_k32.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.POINTER(_OVERLAPPED)]
_k32.ReadFile.argtypes = _k32.WriteFile.argtypes
_k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_k32.GetOverlappedResult.argtypes = [ctypes.c_void_p, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wt.DWORD), wt.BOOL]
_k32.CancelIo.argtypes = [ctypes.c_void_p]
_k32.CloseHandle.argtypes = [ctypes.c_void_p]
_k32.ResetEvent.argtypes = [wt.HANDLE]
_hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(_HIDP_CAPS)]


class InterruptDevice:
    """A HID interface opened for interrupt (input/output) reports with report ID 0."""

    def __init__(self, path: str):
        h = _k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_RW, None,
                             OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None)
        if h in (None, INVALID_HANDLE):
            raise HIDError(ctypes.get_last_error(), f"cannot open {path}")
        self.h = h
        pp, caps = ctypes.c_void_p(), _HIDP_CAPS()
        if _hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
            _hid.HidP_GetCaps(pp, ctypes.byref(caps))
            _hid.HidD_FreePreparsedData(pp)
        self.out_len = caps.OutputReportByteLength or 65
        self.in_len = caps.InputReportByteLength or 65
        self.event = _k32.CreateEventW(None, True, False, None)

    def _io(self, fn, buf, timeout_ms: int) -> int:
        _k32.ResetEvent(self.event)
        ov, n = _OVERLAPPED(hEvent=self.event), wt.DWORD()
        if not fn(self.h, buf, len(buf), ctypes.byref(n), ctypes.byref(ov)):
            if ctypes.get_last_error() != ERROR_IO_PENDING:
                raise HIDError(ctypes.get_last_error(), "HID I/O failed")
            if _k32.WaitForSingleObject(self.event, timeout_ms) != WAIT_OBJECT_0:
                _k32.CancelIo(self.h)
                _k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), True)
                raise TimeoutError
            _k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), False)
        return n.value

    def write(self, packet: bytes, timeout_ms: int = 500) -> None:
        buf = (ctypes.c_ubyte * self.out_len)(*(b"\x00" + packet).ljust(self.out_len, b"\x00"))
        self._io(_k32.WriteFile, buf, timeout_ms)

    def read(self, timeout_ms: int = 500) -> bytes:
        buf = (ctypes.c_ubyte * self.in_len)()
        n = self._io(_k32.ReadFile, buf, timeout_ms)
        return bytes(buf)[1:n]

    def close(self) -> None:
        _k32.CloseHandle(self.event)
        _k32.CloseHandle(self.h)
