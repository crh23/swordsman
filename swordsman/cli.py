"""Command-line interface: `python -m swordsman <command> ...`"""
from __future__ import annotations

import argparse
import sys
import tomllib

from . import __version__
from . import protocol as P
from .device import DeviceNotFound, Keyboard, find_keyboards

DIRECTIONS = {"right": 0, "left": 1, "down": 2, "up": 3}


def _profile(value: str) -> int:
    p = int(value)
    if not 1 <= p <= 3:
        raise argparse.ArgumentTypeError("profile is 1, 2 or 3 (G1-G3)")
    return p - 1


def _mode(value: str) -> P.Mode:
    try:
        return P.MODE_ALIASES[value.lower()]
    except KeyError:
        raise argparse.ArgumentTypeError(f"unknown mode; choose from {', '.join(P.MODE_ALIASES)}")


def _parse_events(spec: str) -> list[tuple[str, int, int]]:
    """'down:lctrl, tap:c, up:lctrl, wait:100' -> events."""
    events: list[tuple[str, int, int]] = []
    for item in [s.strip() for s in spec.split(",") if s.strip()]:
        kind, _, arg = item.partition(":")
        kind = kind.lower()
        if kind == "wait":
            if not events:
                raise ValueError("a macro cannot start with wait")
            k, h, d = events[-1]
            events[-1] = (k, h, d + int(arg))
        elif kind in ("down", "up"):
            events.append((kind, P.resolve_hid(arg), 0))
        elif kind == "tap":
            h = P.resolve_hid(arg)
            events += [("down", h, 10), ("up", h, 10)]
        else:
            raise ValueError(f"bad macro step '{item}' (use down:, up:, tap:, wait:)")
    return events


def cmd_info(kb: Keyboard, args) -> None:
    print(f"model      : {kb.model.name} (VID {P.VENDOR_ID:04X} PID {kb.model.pid:04X})")
    print(f"layout     : {kb.layout}-key")
    print(f"firmware   : {kb.firmware}")
    print(f"framing    : {'7-byte' if kb.seven_byte_framing else '6-byte'} bulk reports")
    status = kb.status()
    print(f"status     : {P.describe_status(status)} ({status.hex(' ')})")


def cmd_profile(kb: Keyboard, args) -> None:
    kb.set_profile(args.profile)
    print(f"switched to profile G{args.profile + 1}")


def cmd_light(kb: Keyboard, args) -> None:
    kw = {}
    if args.brightness is not None:
        kw["brightness"] = args.brightness
    if args.speed is not None:
        kw["speed"] = args.speed
    if args.color:
        kw["color"] = P.parse_color(args.color)
    if args.direction:
        kw["direction"] = DIRECTIONS[args.direction]
    report = kb.set_lighting(args.mode, **kw)
    print(f"lighting: {args.mode.name.lower()}  [{report.hex(' ')}]")


def cmd_rate(kb: Keyboard, args) -> None:
    kb.set_report_rate(args.hz)
    print(f"report rate set to {args.hz} Hz")


def cmd_remap(kb: Keyboard, args) -> None:
    vk = P.resolve_vk(args.key)
    targets = [t for t in args.target.split("+") if t]
    hids = [P.resolve_hid(t) for t in targets]
    if len(hids) == 1:
        kb.key_remap(args.profile, vk, hids[0])
    else:
        kb.key_combo(args.profile, vk, hids)
    print(f"G{args.profile + 1}: {args.key} -> {args.target}")


def cmd_disable(kb: Keyboard, args) -> None:
    for k in args.keys:
        kb.key_disable(args.profile, P.resolve_vk(k))
        print(f"G{args.profile + 1}: {k} disabled")


def cmd_default(kb: Keyboard, args) -> None:
    keys = args.keys
    if args.all:
        keys = [P.VK_NAMES[v] for v in P.KEY_INDEX_VK[kb.layout]]
    for k in keys:
        kb.key_default(args.profile, P.resolve_vk(k))
    print(f"G{args.profile + 1}: restored {len(keys)} key(s) to default")


def cmd_macro(kb: Keyboard, args) -> None:
    events = _parse_events(args.steps)
    kb.key_macro(args.profile, P.resolve_vk(args.key), events, args.repeat)
    print(f"G{args.profile + 1}: {args.key} -> macro of {len(events)} events, repeat {args.repeat}")


def cmd_colors(kb: Keyboard, args) -> None:
    base = P.parse_color(args.all) if args.all else (0, 0, 0)
    colors = {i: base for i in range(P.KEY_LED_COUNT[kb.layout])}
    side = P.parse_color(args.side) if args.side else base
    for spec in args.key or []:
        name, _, col = spec.partition("=")
        rgb = P.parse_color(col)
        for n in name.split(","):
            colors[P.key_index(kb.layout, P.resolve_vk(n))] = rgb
    kb.set_custom_colors(colors, brightness=args.brightness, side=[side] * P.SIDE_LED_COUNT)
    print(f"custom colours written for {len(colors)} keys and the side strip")


def cmd_keys(kb: Keyboard | None, args) -> None:
    layout = args.layout or (kb.layout if kb else "88")
    for i, vk in enumerate(P.KEY_INDEX_VK[layout]):
        print(f"{i:3d}  {P.VK_NAMES.get(vk, hex(vk))}")


def cmd_reset(kb: Keyboard, args) -> None:
    if not args.yes:
        sys.exit("factory reset erases all on-board profiles; re-run with --yes to confirm")
    kb.factory_reset()
    print("factory reset sent; the keyboard will restart")


def cmd_dump_key(kb: Keyboard, args) -> None:
    raw = kb.read_key(args.profile, P.resolve_vk(args.key))
    for i in range(0, 64, 16):
        print(f"{i:04x}  {raw[i:i + 16].hex(' ')}")


def cmd_apply(kb: Keyboard, args) -> None:
    """Apply a TOML config. See README for the format."""
    with open(args.file, "rb") as f:
        cfg = tomllib.load(f)
    if "report_rate" in cfg:
        kb.set_report_rate(int(cfg["report_rate"]))
        print(f"report rate {cfg['report_rate']} Hz")
    for pname, prof in sorted(cfg.get("profile", {}).items()):
        p = _profile(pname)
        kb.set_profile(p)
        print(f"profile G{p + 1}")
        light = prof.get("lighting")
        if light:
            kw = {}
            for k in ("brightness", "speed"):
                if k in light:
                    kw[k] = int(light[k])
            if "color" in light:
                kw["color"] = P.parse_color(light["color"])
            if "direction" in light:
                kw["direction"] = DIRECTIONS[light["direction"]]
            mode = _mode(light["mode"])
            if mode == P.Mode.CUSTOM:
                base = P.parse_color(light.get("color", "000000"))
                colors = {i: base for i in range(P.KEY_LED_COUNT[kb.layout])}
                for keys, col in light.get("keys", {}).items():
                    for n in keys.split(","):
                        colors[P.key_index(kb.layout, P.resolve_vk(n))] = P.parse_color(col)
                side = P.parse_color(light.get("side", light.get("color", "000000")))
                kb.set_custom_colors(colors, brightness=kw.get("brightness", 15),
                                     side=[side] * P.SIDE_LED_COUNT)
            else:
                kb.set_lighting(mode, **kw)
            print(f"  lighting {mode.name.lower()}")
        for key, target in prof.get("keys", {}).items():
            vk = P.resolve_vk(key)
            if target == "default":
                kb.key_default(p, vk)
            elif target == "disable":
                kb.key_disable(p, vk)
            elif isinstance(target, dict) and "macro" in target:
                kb.key_macro(p, vk, _parse_events(target["macro"]), int(target.get("repeat", 1)))
            else:
                hids = [P.resolve_hid(t) for t in str(target).split("+") if t]
                if len(hids) == 1:
                    kb.key_remap(p, vk, hids[0])
                else:
                    kb.key_combo(p, vk, hids)
            print(f"  {key} -> {target}")
    if "active_profile" in cfg:
        kb.set_profile(_profile(str(cfg["active_profile"])))
        print(f"active profile G{cfg['active_profile']}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="swordsman", description="Configure DREVO BladeMaster keyboards.")
    ap.add_argument("--version", action="version", version=f"swordsman {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list connected keyboards")
    sub.add_parser("info", help="show model, firmware and status")

    s = sub.add_parser("profile", help="switch the active on-board profile")
    s.add_argument("profile", type=_profile, help="1-3")

    s = sub.add_parser("light", help="set the lighting effect")
    s.add_argument("mode", type=_mode, help=", ".join(P.MODE_ALIASES))
    s.add_argument("-b", "--brightness", type=int, help="0-15")
    s.add_argument("-s", "--speed", type=int, help="0-4 (animated modes)")
    s.add_argument("-c", "--color", help="RRGGBB or name (static/breathing/stars/reactive/aurora)")
    s.add_argument("-d", "--direction", choices=DIRECTIONS, help="rainbow direction")

    s = sub.add_parser("rate", help="set USB report rate")
    s.add_argument("hz", type=int, choices=[125, 250, 500, 1000])

    s = sub.add_parser("remap", help="make a key send another key or a combo")
    s.add_argument("key")
    s.add_argument("target", help="key name, combo like lctrl+c, or a HID code like 0x68")
    s.add_argument("-p", "--profile", type=_profile, default=0)

    s = sub.add_parser("disable", help="disable keys")
    s.add_argument("keys", nargs="+")
    s.add_argument("-p", "--profile", type=_profile, default=0)

    s = sub.add_parser("default", help="restore keys to their default function")
    s.add_argument("keys", nargs="*")
    s.add_argument("--all", action="store_true")
    s.add_argument("-p", "--profile", type=_profile, default=0)

    s = sub.add_parser("macro", help="assign a macro, e.g. 'down:lctrl,tap:c,up:lctrl'")
    s.add_argument("key")
    s.add_argument("steps")
    s.add_argument("-r", "--repeat", type=int, default=1)
    s.add_argument("-p", "--profile", type=_profile, default=0)

    s = sub.add_parser("colors", help="per-key colours (switches to custom mode)")
    s.add_argument("--all", help="base colour for every key")
    s.add_argument("--key", action="append", metavar="KEYS=RRGGBB", help="e.g. w,a,s,d=ff0000")
    s.add_argument("--side", metavar="RRGGBB", help="side strip colour (default: the --all colour)")
    s.add_argument("-b", "--brightness", type=int, default=15)

    s = sub.add_parser("keys", help="list key names for the layout")
    s.add_argument("--layout", choices=["87", "88", "91"], help="default: the connected keyboard's, else 88")

    s = sub.add_parser("reset", help="factory reset (erases on-board data)")
    s.add_argument("--yes", action="store_true")

    s = sub.add_parser("dump-key", help="debug: read a key's on-board entry")
    s.add_argument("key")
    s.add_argument("-p", "--profile", type=_profile, default=0)

    s = sub.add_parser("apply", help="apply a TOML configuration file")
    s.add_argument("file")
    return ap


COMMANDS = {
    "info": cmd_info, "profile": cmd_profile, "light": cmd_light, "rate": cmd_rate,
    "remap": cmd_remap, "disable": cmd_disable, "default": cmd_default, "macro": cmd_macro,
    "colors": cmd_colors, "keys": cmd_keys, "reset": cmd_reset, "dump-key": cmd_dump_key,
    "apply": cmd_apply,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "keys" and args.layout:
        cmd_keys(None, args)
        return 0
    if args.cmd == "list":
        boards = find_keyboards()
        if not boards:
            print("no BladeMaster keyboards found")
            return 1
        for model, path in boards:
            print(f"{model.name}  {path}")
        return 0
    try:
        kb = Keyboard.open()
    except (DeviceNotFound, OSError) as e:
        if args.cmd == "keys":
            cmd_keys(None, args)
            return 0
        print(e, file=sys.stderr)
        return 1
    try:
        COMMANDS[args.cmd](kb, args)
    except (KeyError, ValueError, OSError) as e:
        print(f"error: {e.args[0] if isinstance(e, KeyError) else e}", file=sys.stderr)
        return 2
    finally:
        kb.close()
    return 0
