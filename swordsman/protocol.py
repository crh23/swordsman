"""DREVO BladeMaster vendor protocol, reconstructed from DREVO Power Console 1.1.1.9.

From static analysis of Drevo.DriverComm.dll, Drevo.Config.dll and
Drevo.MainDlg.dll.  Function addresses in comments are in Drevo.MainDlg.dll
unless noted.

Transport (Drevo.DriverComm.dll):
  * Vendor HID collection: interface MI_00, usage page 0xFF00 / usage 0x0001,
    report ID 5, 7 data bytes (8-byte feature report incl. report ID).
  * Commands are 8-byte feature reports  [05, op, a, b, c, d, e, f]  sent with
    HidD_SetFeature.
  * Queries send the command, then read the reply in 8-byte chunks with
    IOCTL_HID_GET_FEATURE (HidD_GetFeature).
  * Bulk payloads (key assignments, per-key colours) are split into reports;
    see chunk_payload() for the two framings DriverComm supports.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

VENDOR_ID = 0x1A2C  # "6700" in Drevo.Config.dll
REPORT_ID = 5


# --------------------------------------------------------------------------
# Device models (Drevo.Config.dll device table; layout type ids from
# Drevo.MainDlg.dll FUN_10052fe0 / FUN_10051450).
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Model:
    name: str
    pid: int
    layout_type: int  # internal DPC layout id (1/5/9 = 87, 2/6 = 88, 4/8 = 91)

    @property
    def layout(self) -> str:
        if self.layout_type in (1, 5, 9):
            return "87"
        if self.layout_type in (2, 6):
            return "88"
        return "91"


MODELS = [
    Model("BladeMaster PRO 87", 46462, 1),  # 0xB57E
    Model("BladeMaster PRO 88", 46478, 2),  # 0xB58E
    Model("BladeMaster PRO 91", 46526, 4),  # 0xB5BE
    Model("BladeMaster TE 87", 46367, 5),   # 0xB51F
    Model("BladeMaster TE 88", 46479, 6),   # 0xB58F
    Model("BladeMaster TE 91", 46527, 8),   # 0xB5BF
]
MODELS_BY_PID = {m.pid: m for m in MODELS}


# --------------------------------------------------------------------------
# Opcodes (byte 1 of a command report).
# --------------------------------------------------------------------------
class Op(IntEnum):
    FIRMWARE = 0xF4        # query, 0x20-byte ASCII reply e.g. "Pro88_H0.01_S2.03" (StartupMgrDlg)
    FACTORY_RESET = 0xF6   # 05 F6                      (FUN_10018850)
    REPORT_RATE = 0xF7     # 05 F7 <1|2|4|8 ms>         (FUN_100186f0)
    STATUS = 0xFA          # query, 8-byte reply        (FUN_1000bf10)
    PROFILE = 0xFB         # 05 FB <profile 0..2>       (FUN_10038350)
    KEY_QUERY = 0xFC       # 05 FC <profile> <hid>, 0x100-byte reply (FUN_10054b30)
    COLOR_QUERY = 0xFD     # 05 FD <profile>, 0x198-byte reply      (FUN_10054b30)
    LIGHTING = 0xFE        # 05 FE <mode> <b3..b7>      (FUN_100555a0 and slider handlers)


def command(op: int, *args: int) -> bytes:
    data = [REPORT_ID, op, *args]
    if len(data) > 8:
        raise ValueError("command too long")
    return bytes(data + [0] * (8 - len(data)))


# --------------------------------------------------------------------------
# Lighting ("Radi-RGB").  Row layout matches DPC's t_radiprofile table:
#   05 FE <mode> <byte3> <byte4> <byte5> <byte6> <byte7>
# byte3: bits 0-3 brightness (0-15), bits 4-6 speed (0-4), bit 7 set for Static.
# byte4..6: R, G, B for colour modes; byte4 = direction for Rainbow.
# Defaults come from FUN_10046b60 (database seeding).
# --------------------------------------------------------------------------
class Mode(IntEnum):
    OFF = 0
    STATIC = 1
    SPECTRUM = 2
    RAINBOW = 3
    POWER_GAUGE = 4
    BREATHING = 5
    TWINKLING_STARS = 6
    REACTIVE = 7
    MARQUEE = 8
    AURORA = 9
    ICY_FIRE = 10
    FN = 11
    CUSTOM = 12


MODE_ALIASES = {
    "off": Mode.OFF, "static": Mode.STATIC, "spectrum": Mode.SPECTRUM,
    "rainbow": Mode.RAINBOW, "power-gauge": Mode.POWER_GAUGE, "breathing": Mode.BREATHING,
    "twinkling-stars": Mode.TWINKLING_STARS, "stars": Mode.TWINKLING_STARS,
    "reactive": Mode.REACTIVE, "marquee": Mode.MARQUEE, "aurora": Mode.AURORA,
    "icy-fire": Mode.ICY_FIRE, "fn": Mode.FN, "custom": Mode.CUSTOM,
}

# mode -> (byte3, byte4, byte5, byte6, byte7) as seeded by DPC
LIGHTING_DEFAULTS = {
    Mode.STATIC: (0x8F, 0xFF, 0xE1, 0x00, 0x00),
    Mode.SPECTRUM: (0x2F, 0x00, 0x00, 0x00, 0x00),
    Mode.RAINBOW: (0x2F, 0x01, 0x00, 0x00, 0x00),
    Mode.POWER_GAUGE: (0x2F, 0x00, 0x00, 0x00, 0x00),
    Mode.BREATHING: (0x2F, 0xFF, 0xE1, 0x00, 0x00),
    Mode.TWINKLING_STARS: (0x2F, 0xFF, 0xE1, 0x00, 0x00),
    Mode.REACTIVE: (0x2F, 0xFF, 0xE1, 0x00, 0x00),
    Mode.MARQUEE: (0x2F, 0x00, 0x00, 0x00, 0x00),
    Mode.AURORA: (0x2F, 0xFF, 0xE1, 0x00, 0x00),
    Mode.ICY_FIRE: (0x2F, 0x00, 0xFF, 0xE1, 0x00),
    Mode.FN: (0x30, 0x00, 0xFF, 0xE1, 0x00),
    Mode.CUSTOM: (0x0F, 0x00, 0x00, 0x00, 0x00),
}

COLOR_MODES = {Mode.STATIC, Mode.BREATHING, Mode.TWINKLING_STARS, Mode.REACTIVE, Mode.AURORA}
SPEED_MODES = {Mode(m) for m in range(2, 10)}  # FUN_100168d0: (mode - 2) < 8


class Direction(IntEnum):
    """Rainbow direction (FUN_10016dd0 radio buttons)."""
    RIGHT = 0
    LEFT = 1
    DOWN = 2
    UP = 3


def lighting_command(
    mode: Mode,
    brightness: int | None = None,
    speed: int | None = None,
    color: tuple[int, int, int] | None = None,
    direction: int | None = None,
) -> bytes:
    mode = Mode(mode)
    if mode == Mode.OFF:
        return command(Op.LIGHTING, 0)
    b3, b4, b5, b6, b7 = LIGHTING_DEFAULTS[mode]
    if brightness is not None:
        if not 0 <= brightness <= 15:
            raise ValueError("brightness must be 0-15")
        b3 = (b3 & 0xF0) | brightness
    if speed is not None:
        if not 0 <= speed <= 4:
            raise ValueError("speed must be 0-4")
        if mode not in SPEED_MODES:
            raise ValueError(f"{mode.name.lower()} has no speed setting")
        b3 = (b3 & 0x8F) | (speed << 4)
    if mode == Mode.STATIC:
        b3 |= 0x80  # DPC forces bit 7 for Static (FUN_1000bf10)
    if color is not None:
        if mode not in COLOR_MODES:
            raise ValueError(f"{mode.name.lower()} does not take a colour")
        b4, b5, b6 = color
    if direction is not None:
        if mode != Mode.RAINBOW:
            raise ValueError("direction only applies to rainbow")
        b4 = int(direction) & 0x03
    return command(Op.LIGHTING, int(mode), b3, b4, b5, b6, b7)


# --------------------------------------------------------------------------
# Key tables.  Index -> Windows virtual-key code, per layout
# (FUN_10052490 = 87, FUN_100527d0 = 88, FUN_10052b20 = 91).
# The same index is used for key-assignment slots and per-key colour slots.
# --------------------------------------------------------------------------
KEY_INDEX_VK = {
    "87": [
        0x1B, 0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x7B, 0x2C, 0x91, 0x13,
        0xC0, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x30, 0xBD, 0xBB, 0x08, 0x2D, 0x24,
        0x21, 0x09, 0x51, 0x57, 0x45, 0x52, 0x54, 0x59, 0x55, 0x49, 0x4F, 0x50, 0xDB, 0xDD, 0xDC, 0x2E,
        0x23, 0x22, 0x14, 0x41, 0x53, 0x44, 0x46, 0x47, 0x48, 0x4A, 0x4B, 0x4C, 0xBA, 0xDE, 0x0D, 0xA0,
        0x5A, 0x58, 0x43, 0x56, 0x42, 0x4E, 0x4D, 0xBC, 0xBE, 0xBF, 0xA1, 0x26, 0xA2, 0x5B, 0xA4, 0x20,
        0xA5, 0x5D, 0xFE, 0xA3, 0x25, 0x28, 0x27, 0xC8, 0xC9, 0xCA, 0xCB,
    ],
    "88": [
        0x1B, 0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x7B, 0x2C, 0x91, 0x13,
        0xC0, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x30, 0xBD, 0xBB, 0x08, 0x2D, 0x24,
        0x21, 0x09, 0x51, 0x57, 0x45, 0x52, 0x54, 0x59, 0x55, 0x49, 0x4F, 0x50, 0xDB, 0xDD, 0x0D, 0x2E,
        0x23, 0x22, 0x14, 0x41, 0x53, 0x44, 0x46, 0x47, 0x48, 0x4A, 0x4B, 0x4C, 0xBA, 0xDE, 0xDC, 0xA0,
        0xE2, 0x5A, 0x58, 0x43, 0x56, 0x42, 0x4E, 0x4D, 0xBC, 0xBE, 0xBF, 0xA1, 0x26, 0xA2, 0x5B, 0xA4,
        0x20, 0xA5, 0x5D, 0xFE, 0xA3, 0x25, 0x28, 0x27, 0xC8, 0xC9, 0xCA, 0xCB,
    ],
    "91": [
        0x1B, 0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x7B, 0x2C, 0x91, 0x13,
        0xC0, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x30, 0xBD, 0xBB, 0x89, 0x08, 0x2D,
        0x24, 0x21, 0x09, 0x51, 0x57, 0x45, 0x52, 0x54, 0x59, 0x55, 0x49, 0x4F, 0x50, 0xDB, 0xDD, 0x0D,
        0x2E, 0x23, 0x22, 0x14, 0x41, 0x53, 0x44, 0x46, 0x47, 0x48, 0x4A, 0x4B, 0x4C, 0xBA, 0xDE, 0xDC,
        0xA0, 0x5A, 0x58, 0x43, 0x56, 0x42, 0x4E, 0x4D, 0xBC, 0xBE, 0xBF, 0x87, 0xA1, 0x26, 0xA2, 0x5B,
        0xA4, 0x8B, 0x20, 0x8A, 0x88, 0xA5, 0xFE, 0xA3, 0x25, 0x28, 0x27,
    ],
}

# Slots per profile in the key-assignment address space (FUN_10051450).
SLOTS_PER_PROFILE = {"87": 0x5B, "88": 0x5C, "91": 0x5F}
# Per-key colour payload: header byte 3 per layout (FUN_10055080). It is the LED count:
# the keys, then the 40-LED side strip (strip confirmed by eye on a PRO 88).
COLOR_LAYOUT_BYTE = {"87": 0x7F, "88": 0x80, "91": 0x83}
COLOR_PAYLOAD_LEN = 0x198
SIDE_LED_COUNT = 40
KEY_LED_COUNT = {layout: n - SIDE_LED_COUNT for layout, n in COLOR_LAYOUT_BYTE.items()}

# Windows VK code -> human key name.
VK_NAMES = {
    0x08: "backspace", 0x09: "tab", 0x0D: "enter", 0x13: "pause", 0x14: "capslock", 0x1B: "esc",
    0x20: "space", 0x21: "pageup", 0x22: "pagedown", 0x23: "end", 0x24: "home",
    0x25: "left", 0x26: "up", 0x27: "right", 0x28: "down", 0x2C: "printscreen", 0x2D: "insert",
    0x2E: "delete", 0x5B: "lwin", 0x5C: "rwin", 0x5D: "menu", 0x91: "scrolllock",
    0xA0: "lshift", 0xA1: "rshift", 0xA2: "lctrl", 0xA3: "rctrl", 0xA4: "lalt", 0xA5: "ralt",
    0xBA: "semicolon", 0xBB: "equal", 0xBC: "comma", 0xBD: "minus", 0xBE: "period", 0xBF: "slash",
    0xC0: "grave", 0xDB: "lbracket", 0xDC: "backslash", 0xDD: "rbracket", 0xDE: "quote",
    0xE2: "iso-backslash", 0xFE: "fn",
    0xC8: "knob-click", 0xC9: "knob-double", 0xCA: "knob-ccw", 0xCB: "knob-cw",
    # JIS keys on the 91-key layout; DPC uses their HID usages as VK codes
    0x87: "ro", 0x88: "kana", 0x89: "yen", 0x8A: "henkan", 0x8B: "muhenkan",
}
for _c in range(0x30, 0x3A):
    VK_NAMES[_c] = chr(_c)
for _c in range(0x41, 0x5B):
    VK_NAMES[_c] = chr(_c).lower()
for _i in range(12):
    VK_NAMES[0x70 + _i] = f"f{_i + 1}"

# Windows VK -> HID keyboard usage, positional (US), as DPC's FUN_10053030 /
# FUN_100521a0 produce it.  Special DPC values kept verbatim (fn = 0xFE,
# knob actions = 0x70..0x73).
VK_TO_HID = {
    0x08: 0x2A, 0x09: 0x2B, 0x0D: 0x28, 0x13: 0x48, 0x14: 0x39, 0x1B: 0x29, 0x20: 0x2C,
    0x21: 0x4B, 0x22: 0x4E, 0x23: 0x4D, 0x24: 0x4A, 0x25: 0x50, 0x26: 0x52, 0x27: 0x4F, 0x28: 0x51,
    0x2C: 0x46, 0x2D: 0x49, 0x2E: 0x4C, 0x30: 0x27, 0x5B: 0xE3, 0x5C: 0xE7, 0x5D: 0x65, 0x91: 0x47,
    0xA0: 0xE1, 0xA1: 0xE5, 0xA2: 0xE0, 0xA3: 0xE4, 0xA4: 0xE2, 0xA5: 0xE6,
    0xBA: 0x33, 0xBB: 0x2E, 0xBC: 0x36, 0xBD: 0x2D, 0xBE: 0x37, 0xBF: 0x38, 0xC0: 0x35,
    0xDB: 0x2F, 0xDC: 0x31, 0xDD: 0x30, 0xDE: 0x34, 0xE2: 0x64, 0xFE: 0xFE,
    0xC8: 0x70, 0xC9: 0x71, 0xCA: 0x72, 0xCB: 0x73,
    0x87: 0x87, 0x88: 0x88, 0x89: 0x89, 0x8A: 0x8A, 0x8B: 0x8B,  # as in the 91 firmware keymaps
}
for _c in range(0x31, 0x3A):
    VK_TO_HID[_c] = _c - 0x13
for _i, _c in enumerate(range(0x41, 0x5B)):
    VK_TO_HID[_c] = 0x04 + _i
for _i in range(12):
    VK_TO_HID[0x70 + _i] = 0x3A + _i

# Extra HID targets that are not physical keys on a TKL but are valid outputs.
EXTRA_HID_NAMES = {
    "numlock": 0x53, "kp-slash": 0x54, "kp-star": 0x55, "kp-minus": 0x56, "kp-plus": 0x57,
    "kp-enter": 0x58, "kp-1": 0x59, "kp-2": 0x5A, "kp-3": 0x5B, "kp-4": 0x5C, "kp-5": 0x5D,
    "kp-6": 0x5E, "kp-7": 0x5F, "kp-8": 0x60, "kp-9": 0x61, "kp-0": 0x62, "kp-dot": 0x63,
    "f13": 0x68, "f14": 0x69, "f15": 0x6A, "f16": 0x6B, "f17": 0x6C, "f18": 0x6D,
    "f19": 0x6E, "f20": 0x6F,
}

NAME_TO_VK = {v: k for k, v in VK_NAMES.items()}
NAME_ALIASES = {
    "escape": "esc", "return": "enter", "bksp": "backspace", "caps": "capslock",
    "ctrl": "lctrl", "shift": "lshift", "alt": "lalt", "win": "lwin", "gui": "lwin",
    "altgr": "ralt", "ins": "insert", "del": "delete", "pgup": "pageup", "pgdn": "pagedown",
    "prtsc": "printscreen", "scroll": "scrolllock", "`": "grave", "-": "minus", "=": "equal",
    "[": "lbracket", "]": "rbracket", ";": "semicolon", "'": "quote", ",": "comma", ".": "period",
    "/": "slash", "\\": "backslash", "hash": "backslash",
}


def resolve_vk(name: str) -> int:
    n = name.strip().lower()
    n = NAME_ALIASES.get(n, n)
    if n in NAME_TO_VK:
        return NAME_TO_VK[n]
    raise KeyError(f"unknown key '{name}'")


def resolve_hid(name: str) -> int:
    n = name.strip().lower()
    n = NAME_ALIASES.get(n, n)
    if n in EXTRA_HID_NAMES:
        return EXTRA_HID_NAMES[n]
    if n.startswith("0x"):
        return int(n, 16)
    return VK_TO_HID[resolve_vk(n)]


def key_index(layout: str, vk: int) -> int:
    try:
        return KEY_INDEX_VK[layout].index(vk)
    except ValueError:
        raise KeyError(f"key {VK_NAMES.get(vk, hex(vk))} is not on the {layout}-key layout") from None


# --------------------------------------------------------------------------
# Key assignment payloads (0x100 bytes, sent as a bulk write).
#   [FF, flag, slot>>4, (slot<<4)&FF, repeat, (hid, timing)*...]
#   slot = profile * SLOTS_PER_PROFILE + key_index        (FUN_10051450)
#   timing byte: bit7 = release, bits5-6 = unit, bits0-4 = count  (FUN_10052e60)
#   Default  -> all zero after the header                (FUN_10053e90)
#   Disable  -> all 0xFF after the header                (FUN_10053f40)
#   Remap    -> repeat 0, [hid, 00, hid, 80]             (FUN_100539e0)
#   Combo    -> repeat 1, [m, 01, k, 01, m, 81, k, 81]   (FUN_10053ba0)
# --------------------------------------------------------------------------
KEY_PAYLOAD_LEN = 0x100


def timing_byte(release: bool, delay_ms: int) -> int:
    """Encode a macro event timing byte (FUN_10052e60)."""
    unit = 0
    if delay_ms <= 0:
        count = 0
    elif delay_ms <= 10:
        count = 1
    elif delay_ms <= 310:
        count = delay_ms // 10
    elif delay_ms <= 1550:
        count, unit = delay_ms // 50, 1
    elif delay_ms <= 3100:
        count, unit = delay_ms // 100, 2  # confirmed on hardware: 2x unit 1, 1/10 of unit 3
    else:
        count, unit = min(delay_ms, 31000) // 1000, 3
    return (0x80 if release else 0) | (unit << 5) | (count & 0x1F)


def _key_header(layout: str, profile: int, vk: int, flag: int = 0) -> bytearray:
    if not 0 <= profile <= 2:
        raise ValueError("profile must be 0-2")
    slot = profile * SLOTS_PER_PROFILE[layout] + key_index(layout, vk)
    buf = bytearray(KEY_PAYLOAD_LEN)
    buf[0] = 0xFF
    buf[1] = flag
    buf[2] = (slot >> 4) & 0xFF
    buf[3] = (slot << 4) & 0xFF
    return buf


def key_default_payload(layout: str, profile: int, vk: int) -> bytes:
    return bytes(_key_header(layout, profile, vk))


def key_disable_payload(layout: str, profile: int, vk: int) -> bytes:
    buf = _key_header(layout, profile, vk)
    buf[4:] = b"\xff" * (KEY_PAYLOAD_LEN - 4)
    return bytes(buf)


def key_remap_payload(layout: str, profile: int, vk: int, hid: int) -> bytes:
    buf = _key_header(layout, profile, vk)
    buf[4] = 0
    buf[5:9] = bytes([hid, timing_byte(False, 0), hid, timing_byte(True, 0)])
    return bytes(buf)


def key_combo_payload(layout: str, profile: int, vk: int, hids: list[int]) -> bytes:
    """Press all `hids` in order, then release them in order (like DPC shortcuts)."""
    if not 1 <= len(hids) <= 60:
        raise ValueError("combo needs 1-60 keys")
    buf = _key_header(layout, profile, vk)
    buf[4] = 1
    events = []
    for h in hids:
        events += [h, timing_byte(False, 10)]
    for h in hids:
        events += [h, timing_byte(True, 10)]
    buf[5:5 + len(events)] = bytes(events)
    return bytes(buf)


# The keyboard's macro clock runs slow: a delay encoded as 1000 ms lasts about 1.92 s
# (measured on a PRO 88, firmware S2.03). Macro delays are divided by this so they
# last as long as written.
MACRO_CLOCK_FACTOR = 1.92


def key_macro_payload(
    layout: str, profile: int, vk: int, events: list[tuple[str, int, int]], repeat: int = 1
) -> bytes:
    """events: list of ('down'|'up', hid, delay_after_ms), delays in real milliseconds.
    Up to 125 events."""
    if not 0 <= repeat <= 255:
        raise ValueError("repeat must be 0-255")
    buf = _key_header(layout, profile, vk)
    buf[4] = repeat
    pos = 5
    for kind, hid, delay in events:
        if pos + 2 > KEY_PAYLOAD_LEN:
            raise ValueError("macro too long")
        buf[pos] = hid
        buf[pos + 1] = timing_byte(kind == "up", round(delay / MACRO_CLOCK_FACTOR))
        pos += 2
    return bytes(buf)


# --------------------------------------------------------------------------
# Per-key colour payload (Custom mode), 0x198 bytes, bulk write.
#   [F3, 00, 00, layout_byte, (R,G,B) * key_index ..., (R,G,B) * side LED ...]  (FUN_10055080)
# The side strip runs clockwise seen from above: along the back, down the
# right side, right to left along the front, then up the left side (where slot 0 sits on the
# back edge is not pinned down).
# --------------------------------------------------------------------------
def color_payload(
    layout: str,
    colors: dict[int, tuple[int, int, int]],
    side: list[tuple[int, int, int]] | None = None,
) -> bytes:
    buf = bytearray(COLOR_PAYLOAD_LEN)
    buf[0] = 0xF3
    buf[3] = COLOR_LAYOUT_BYTE[layout]
    keys = KEY_LED_COUNT[layout]
    for idx, rgb in colors.items():
        if not 0 <= idx < keys:
            raise ValueError(f"key index {idx} has no LED")
        buf[4 + idx * 3:7 + idx * 3] = bytes(rgb)
    for i, rgb in enumerate((side or [])[:SIDE_LED_COUNT]):
        off = 4 + (keys + i) * 3
        buf[off:off + 3] = bytes(rgb)
    return bytes(buf)


# Status reply (05 FA), as observed on a PRO 88. DPC reads it only before changing the
# lighting mode, and then may send 05 FE 00 02 01 first; it never shows the values.
#   byte 0: active profile 0-2
#   byte 1: lighting effect, 0 = Static ... 8 = Aurora (Mode - 1)
#   byte 2: 1 while Custom per-key colours are on
#   byte 3: usually 3; was 2 for a while after lighting was turned off. Meaning unknown
#   byte 5: always 1. Bytes 4, 6, 7: always 0
def describe_status(status: bytes) -> str:
    profile, effect, custom = status[0], status[1], status[2]
    if custom:
        mode = "custom"
    elif effect <= 8:
        mode = Mode(effect + 1).name.lower().replace("_", "-")
    else:
        mode = f"effect {effect}"
    return f"G{profile + 1}, {mode}"


SEVEN_BYTE_FIRMWARE_MARKER = "180905"


def uses_seven_byte_framing(firmware: str) -> bool:
    """StartupMgrDlg FUN_1002c0b0: firmware strings containing "180905" get
    DriverComm's 7-byte bulk mode (vtable +0x34); all others use 6-byte mode."""
    return SEVEN_BYTE_FIRMWARE_MARKER in firmware


def chunk_payload(payload: bytes, seven_byte: bool = False) -> list[bytes]:
    """Split a bulk payload into feature reports (DriverComm FUN_100019a0).

    7-byte mode: len//7 reports of [05, d0..d6].
    6-byte mode: len//6 reports; the first is [05, d0..d6], every later one is
    [05, 00, next 6 bytes].
    """
    out = []
    if seven_byte:
        for i in range(0, len(payload) // 7 * 7, 7):
            out.append(bytes([REPORT_ID]) + payload[i:i + 7])
        return out
    n = len(payload) // 6
    data = payload + b"\x00" * 8  # DPC reads one byte past 0x198-byte buffers
    out.append(bytes([REPORT_ID]) + data[0:7])
    pos = 7
    for _ in range(1, n):
        out.append(bytes([REPORT_ID, 0]) + data[pos:pos + 6])
        pos += 6
    return out


def parse_color(text: str) -> tuple[int, int, int]:
    t = text.strip().lstrip("#")
    named = {
        "red": "ff0000", "green": "00ff00", "blue": "0000ff", "white": "ffffff",
        "yellow": "ffff00", "cyan": "00ffff", "magenta": "ff00ff", "orange": "ff8000",
        "purple": "8000ff", "pink": "ff40a0", "drevo": "ffe100", "black": "000000",
    }
    t = named.get(t.lower(), t)
    if len(t) != 6:
        raise ValueError(f"bad colour '{text}' (use RRGGBB or a name)")
    v = int(t, 16)
    return (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF
