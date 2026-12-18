"""High-level access to a DREVO BladeMaster keyboard."""
from __future__ import annotations

import time

from . import protocol as P
from .hid import HIDDevice, HIDError, enumerate_paths


class DeviceNotFound(RuntimeError):
    pass


def find_keyboards() -> list[tuple[P.Model, str]]:
    """Return (model, vendor-interface path) for every attached BladeMaster."""
    found = []
    for model in P.MODELS:
        for path in enumerate_paths(P.VENDOR_ID, model.pid):
            low = path.lower()
            if "mi_00" in low and "col04" in low:
                found.append((model, path))
    return found


class Keyboard:
    def __init__(self, model: P.Model, path: str):
        self.model = model
        self.layout = model.layout
        self.dev = HIDDevice(path)
        if self.dev.usage_page != 0xFF00:
            raise HIDError(0, f"unexpected usage page {self.dev.usage_page:#06x} on {path}")
        self._firmware: str | None = None

    @classmethod
    def open(cls) -> "Keyboard":
        boards = find_keyboards()
        if not boards:
            raise DeviceNotFound("no DREVO BladeMaster keyboard found (is it connected by USB?)")
        return cls(*boards[0])

    def close(self) -> None:
        self.dev.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- transport -----------------------------------------------------
    def send(self, report: bytes) -> None:
        self.dev.set_feature(report)

    def query(self, report: bytes, length: int) -> bytes:
        """Send a command, then read `length` bytes back in 8-byte feature reads."""
        self.dev.set_feature(report)
        out = bytearray()
        while len(out) < length:
            out += self.dev.get_feature(P.REPORT_ID, 8, report)
        return bytes(out[:length])

    def bulk(self, payload: bytes) -> None:
        for report in P.chunk_payload(payload, self.seven_byte_framing):
            self.dev.set_feature(report)

    # ---- queries -------------------------------------------------------
    @property
    def firmware(self) -> str:
        if self._firmware is None:
            raw = self.query(P.command(P.Op.FIRMWARE), 0x20)
            self._firmware = raw.split(b"\x00", 1)[0].decode("ascii", "replace")
        return self._firmware

    @property
    def seven_byte_framing(self) -> bool:
        return P.uses_seven_byte_framing(self.firmware)

    def status(self) -> bytes:
        return self.query(P.command(P.Op.STATUS), 8)

    def read_key(self, profile: int, vk: int) -> bytes:
        hid = P.VK_TO_HID[vk]
        return self.query(P.command(P.Op.KEY_QUERY, profile, hid), P.KEY_PAYLOAD_LEN)

    def read_colors(self, profile: int) -> bytes:
        return self.query(P.command(P.Op.COLOR_QUERY, profile), P.COLOR_PAYLOAD_LEN)

    # ---- settings ------------------------------------------------------
    def set_profile(self, profile: int) -> None:
        if not 0 <= profile <= 2:
            raise ValueError("profile must be 0-2")
        self.send(P.command(P.Op.PROFILE, profile))

    def set_lighting(self, mode: P.Mode, **kw) -> bytes:
        report = P.lighting_command(mode, **kw)
        self.send(report)
        return report

    def set_report_rate(self, hz: int) -> None:
        interval = {1000: 1, 500: 2, 250: 4, 125: 8}.get(hz)
        if interval is None:
            raise ValueError("report rate must be 125, 250, 500 or 1000 Hz")
        self.send(P.command(P.Op.REPORT_RATE, interval))

    def factory_reset(self) -> None:
        self.send(P.command(P.Op.FACTORY_RESET))

    # ---- key assignment ------------------------------------------------
    def key_default(self, profile: int, vk: int) -> None:
        self.bulk(P.key_default_payload(self.layout, profile, vk))

    def key_disable(self, profile: int, vk: int) -> None:
        self.bulk(P.key_disable_payload(self.layout, profile, vk))

    def key_remap(self, profile: int, vk: int, hid: int) -> None:
        self.bulk(P.key_remap_payload(self.layout, profile, vk, hid))

    def key_combo(self, profile: int, vk: int, hids: list[int]) -> None:
        self.bulk(P.key_combo_payload(self.layout, profile, vk, hids))

    def key_macro(self, profile: int, vk: int, events, repeat: int = 1) -> None:
        self.bulk(P.key_macro_payload(self.layout, profile, vk, events, repeat))

    # ---- per-key colour (Custom mode) ----------------------------------
    def set_custom_colors(
        self,
        colors: dict[int, tuple[int, int, int]],
        brightness: int = 15,
        side: list[tuple[int, int, int]] | None = None,
    ) -> None:
        self.set_lighting(P.Mode.CUSTOM, brightness=brightness)
        time.sleep(0.03)  # DPC sleeps 30 ms after the FE command (FUN_100555a0)
        self.bulk(P.color_payload(self.layout, colors, side))
