"""Nuvoton ISP (LDROM bootloader) over HID (Windows only), as used by the BladeMaster PRO's NUC121.

Protocol per Nuvoton's open ISPTool (ISPLdCMD.cpp) and the NUC121 LDROM sample (ISP_USER.c):
  request  = 64 bytes: cmd u32 LE, packet index u32 LE, payload (zero padded)
  reply    = 64 bytes: u16 sum of the request as the device holds it after processing,
             2 pad bytes, index+1 u32, then data (CONFIG0 by default)
Every packet is sent as an output report with report ID 0 prepended (65 bytes).

CMD_UPDATE_APROM: the first packet erases the whole APROM, then carries start (ignored,
always 0), total length and 48 data bytes. Continuation packets (cmd 0) carry 56 data bytes.
The reply to the last packet holds at offset 8 a u16 sum of the flash just written.

A session is read-only unless it is created with allow_write=True.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import struct
import time

from .hid.windows import _HIDP_CAPS, enumerate_paths

ISP_VID, ISP_PID = 0x0416, 0x3F00
PACKET = 64

CMD_UPDATE_APROM = 0xA0
CMD_READ_CONFIG = 0xA2
CMD_SYNC_PACKNO = 0xA4
CMD_GET_FWVER = 0xA6
CMD_RUN_APROM = 0xAB
CMD_CONNECT = 0xAE
CMD_GET_DEVICEID = 0xB1
CMD_CONTINUE = 0x00            # continuation packet of the previous command

READ_ONLY_COMMANDS = {CMD_CONNECT, CMD_SYNC_PACKNO, CMD_GET_FWVER, CMD_GET_DEVICEID,
                      CMD_READ_CONFIG, CMD_RUN_APROM}
WRITE_COMMANDS = {CMD_UPDATE_APROM, CMD_CONTINUE}

FIRST_DATA = PACKET - 8 - 8    # 48 bytes after cmd, index, start, length
NEXT_DATA = PACKET - 8         # 56 bytes after cmd, index


def build_packet(cmd: int, index: int, payload: bytes = b"", allow_write: bool = False) -> bytes:
    allowed = READ_ONLY_COMMANDS | (WRITE_COMMANDS if allow_write else set())
    if cmd not in allowed:
        raise PermissionError(f"command 0x{cmd:02X} is not allowed in this session")
    if len(payload) > PACKET - 8:
        raise ValueError("payload too long")
    return (struct.pack("<II", cmd, index) + payload).ljust(PACKET, b"\x00")


def checksum(data: bytes) -> int:
    return sum(data) & 0xFFFF


# --- overlapped HID I/O ------------------------------------------------------------------------
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_hid = ctypes.WinDLL("hid")
GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
FILE_SHARE_RW, OPEN_EXISTING, FILE_FLAG_OVERLAPPED = 3, 3, 0x40000000
INVALID_HANDLE = ctypes.c_void_p(-1).value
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


class IspDevice:
    def __init__(self, path: str):
        h = _k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_RW, None,
                             OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None)
        if h in (None, INVALID_HANDLE):
            raise OSError(ctypes.get_last_error(), "cannot open ISP device")
        self.h = h
        pp, caps = ctypes.c_void_p(), _HIDP_CAPS()
        if _hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
            _hid.HidP_GetCaps(pp, ctypes.byref(caps))
            _hid.HidD_FreePreparsedData(pp)
        self.out_len = caps.OutputReportByteLength or PACKET + 1
        self.in_len = caps.InputReportByteLength or PACKET + 1
        self.event = _k32.CreateEventW(None, True, False, None)

    def _io(self, fn, buf, timeout_ms: int) -> int:
        _k32.ResetEvent(self.event)
        ov, n = _OVERLAPPED(hEvent=self.event), wt.DWORD()
        if not fn(self.h, buf, len(buf), ctypes.byref(n), ctypes.byref(ov)):
            if ctypes.get_last_error() != ERROR_IO_PENDING:
                raise OSError(ctypes.get_last_error(), "HID I/O failed")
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


class IspSession:
    def __init__(self, dev: IspDevice, allow_write: bool = False):
        self.dev, self.index, self.allow_write = dev, 1, allow_write

    def command(self, cmd: int, payload: bytes = b"", reply: bool = True, timeout_ms: int = 500) -> bytes:
        pkt = build_packet(cmd, self.index, payload, self.allow_write)
        self.dev.write(pkt)
        self.index += 2
        if not reply:
            return b""
        r = self.dev.read(timeout_ms)
        got_sum, got_idx = struct.unpack_from("<HxxI", r, 0)
        if got_sum != checksum(pkt) or got_idx != self.index - 1:
            raise IOError(f"bad reply to 0x{cmd:02X}: checksum {got_sum:04X}/{checksum(pkt):04X}, "
                          f"index {got_idx}/{self.index - 1}: {r[:16].hex(' ')}")
        return r[8:]

    def connect(self) -> None:
        self.index = 1
        self.command(CMD_CONNECT, timeout_ms=150)
        self.command(CMD_SYNC_PACKNO, struct.pack("<I", self.index))

    def info(self) -> dict:
        ver = self.command(CMD_GET_FWVER)[0]
        dev_id = struct.unpack_from("<I", self.command(CMD_GET_DEVICEID))[0]
        c0, c1 = struct.unpack_from("<II", self.command(CMD_READ_CONFIG))
        return {"loader_version": ver, "device_id": dev_id, "config0": c0, "config1": c1}

    def update_aprom(self, image: bytes, progress=None) -> int:
        """Erase APROM and program `image` from address 0. Returns the device's u16 flash sum."""
        if not self.allow_write:
            raise PermissionError("session is read-only")
        total = len(image)
        first = image[:FIRST_DATA]
        r = self.command(CMD_UPDATE_APROM, struct.pack("<II", 0, total) + first, timeout_ms=25000)
        done = len(first)
        while done < total:
            chunk = image[done:done + NEXT_DATA]
            r = self.command(CMD_CONTINUE, chunk, timeout_ms=5000)
            done += len(chunk)
            if progress:
                progress(done, total)
        return struct.unpack_from("<H", r, 0)[0]

    def run_aprom(self) -> None:
        self.command(CMD_RUN_APROM, reply=False)


def wait_and_connect(wait_s: float, allow_write: bool = False, log=print) -> tuple[IspDevice, IspSession] | None:
    """Poll for the bootloader (re-plug the keyboard meanwhile) and connect in its start-up window."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        paths = enumerate_paths(ISP_VID, ISP_PID)
        if not paths:
            time.sleep(0.005)
            continue
        log(f"bootloader appeared: {paths[0]}")
        try:
            dev = IspDevice(paths[0])
        except OSError as e:
            log(f"  open failed ({e}); retrying")
            continue
        s = IspSession(dev, allow_write)
        for _ in range(40):
            try:
                s.connect()
                return dev, s
            except (TimeoutError, IOError):
                time.sleep(0.005)
        dev.close()
        log("bootloader did not answer CONNECT (window missed?); re-plug to try again")
    return None


def describe_config(c0: int, c1: int) -> list[str]:
    cbs = (c0 >> 6) & 3
    boot = {0: "LDROM (with IAP)", 1: "LDROM", 2: "APROM (with IAP)", 3: "APROM"}[cbs]
    return [
        f"CONFIG0 = 0x{c0:08X}",
        f"  CBS (bits 7:6)  = {cbs:02b} -> boots from {boot}",
        f"  LOCK (bit 1)    = {(c0 >> 1) & 1} -> flash {'unlocked' if c0 & 2 else 'LOCKED'}",
        f"  DFEN (bit 0)    = {c0 & 1} -> data flash {'disabled' if c0 & 1 else 'enabled'}",
        f"CONFIG1 = 0x{c1:08X}",
    ]
