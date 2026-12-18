"""Show where the main structures are in a BladeMaster PRO/TE firmware image.

    python tools/firmware_info.py firmware/Pro88_H0.01_S2.03.bin
    python tools/firmware_info.py firmware/*.bin --rows

Everything is found from the image itself (see swordsman/firmware.py), so this works for any
model and version that follows the same design, and is the starting point for a patch: it gives
the free space, the effect table, the key framebuffer and which keys are in which row.
Nothing is executed and nothing is written.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swordsman import firmware  # noqa: E402

SUMS = ROOT / "firmware" / "SHA256SUMS"


def stock_names() -> dict[str, str]:
    if not SUMS.exists():
        return {}
    return {d.lower(): n.lstrip("*") for d, n in (l.split(maxsplit=1) for l in SUMS.read_text().splitlines() if l.strip())}


def describe(path: Path, show_rows: bool) -> dict:
    img = path.read_bytes()
    h = hashlib.sha256(img).hexdigest()
    sp, reset = struct.unpack_from("<II", img, 0)
    a = firmware.analyse(img)
    info = {
        "file": str(path),
        "sha256": h,
        "stock": stock_names().get(h),
        "version": a.version.text if a.version else None,
        "board": a.version.board if a.version else None,
        "usb": f"{a.vendor_id:04X}:{a.product_id:04X}" if a.product_id else None,
        "product": a.product,
        "family": a.family,
        "size": a.size,
        "free_from": a.size,
        "free_bytes": a.free_bytes,
        "initial_sp": sp,
        "reset": reset,
        "init_table": a.init_table,
        "effect_table": a.effect_table,
        "init_fns": a.init_fns,
        "effect_fns": a.effect_fns,
        "rainbow_entry": a.rainbow_entry,
        "rainbow_fn": a.effect_fns[firmware.RAINBOW],
        "rainbow_worker": a.rainbow_worker,
        "framebuffer": a.framebuffer,
        "profile_state": a.profile_state,
        "profile_record_size": a.profile_record_size,
        "key_count": a.key_count,
        "rows": a.rows,
        "row_source": a.row_source,
        "spi_profile_sectors_at": a.spi_profile_sectors,
        "notes": a.notes,
    }
    problems = firmware.vector_problems(img)
    if problems:
        info["notes"] = info["notes"] + problems
    return info


def print_text(i: dict, show_rows: bool) -> None:
    hx = lambda v: f"0x{v:X}"  # noqa: E731
    print(f"== {i['file']}")
    print(f"  version      {i['version']}  (board {i['board']}; only flash it to a keyboard reporting {i['board']}_...)")
    print(f"  sha256       {i['sha256']}  {'stock ' + i['stock'] if i['stock'] else 'NOT a listed stock image'}")
    print(f"  USB          {i['usb']}  {i['product']!r}")
    print(f"  size         {hx(i['size'])} bytes; free {i['free_bytes']} bytes from {hx(i['free_from'])} to 0x8000")
    print(f"  vectors      SP {i['initial_sp']:08X}, reset {i['reset']:08X}")
    print(f"  family       {i['family']}")
    print(f"  mode tables  init @{hx(i['init_table'])}, effects @{hx(i['effect_table'])}")
    print(f"               init:    {' '.join(hx(f) for f in i['init_fns'])}")
    print(f"               effects: {' '.join(hx(f) for f in i['effect_fns'])}")
    print(f"  Rainbow      internal mode {firmware.RAINBOW}: table word @{hx(i['rainbow_entry'])} -> {hx(i['rainbow_fn'])}, "
          f"which calls {hx(i['rainbow_worker'])}")
    print(f"  framebuffer  {hx(i['framebuffer'])} ({i['key_count']} keys x RGB, key index order)")
    print(f"  profiles     state {hx(i['profile_state'])}, record size {hx(i['profile_record_size'])}; "
          f"SPI-flash sector table @{hx(i['spi_profile_sectors_at']) if i['spi_profile_sectors_at'] else '?'}")
    print(f"  rows         {[len(r) for r in i['rows']]} keys, top row first; from {i['row_source']}")
    if show_rows:
        for n, row in enumerate(i["rows"]):
            print(f"               row {n}: {row}")
    for note in i["notes"]:
        print(f"  note         {note}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", type=Path, nargs="+")
    ap.add_argument("--rows", action="store_true", help="list the key indices in every row")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()
    out, status = [], 0
    for path in args.images:
        try:
            out.append(describe(path, args.rows))
        except firmware.AnalysisError as e:
            print(f"== {path}\n  could not analyse: {e}", file=sys.stderr)
            status = 1
    if args.json:
        print(json.dumps(out, indent=1))
    else:
        for i in out:
            print_text(i, args.rows)
    return status


if __name__ == "__main__":
    sys.exit(main())
