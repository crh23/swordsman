"""Show where the main structures are in a stock BladeMaster PRO/TE firmware image.

    python tools/firmware_info.py firmware/Pro88_H0.01_S2.03.bin [--rows] [--json]

Works it all out from the image itself (see swordsman/firmware.py).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swordsman import firmware, protocol  # noqa: E402

SUMS = ROOT / "firmware" / "SHA256SUMS"


def describe(path: Path, sums: dict[str, str]) -> dict:
    img = path.read_bytes()
    a = firmware.analyse(img)
    sha = hashlib.sha256(img).hexdigest()
    return {
        "file": str(path), "sha256": sha, "stock": sums.get(sha),
        "version": a.version.text if a.version else None,
        "board": a.version.board if a.version else None,
        "usb": f"{a.vendor_id:04X}:{a.product_id:04X}" if a.product_id else None, "product": a.product,
        "family": a.family, "size": a.size, "free_bytes": a.free_bytes,
        "init_table": a.init_table, "effect_table": a.effect_table,
        "init_fns": a.init_fns, "effect_fns": a.effect_fns,
        "rainbow_entry": a.rainbow_entry, "rainbow_worker": a.rainbow_worker,
        "framebuffer": a.framebuffer, "profile_state": a.profile_state,
        "profile_record_size": a.profile_record_size, "spi_profile_sectors_at": a.spi_profile_sectors,
        "key_count": a.key_count, "rows": a.rows, "row_source": a.row_source,
        "notes": a.notes + firmware.vector_problems(img),
    }


def key_names(layout: str, keys: list[int]) -> str:
    """'33:tab 34:q ...', naming keys from swordsman's (DPC's) key table for the layout."""
    table = protocol.KEY_INDEX_VK.get(layout, [])
    return " ".join(f"{k}:{protocol.VK_NAMES.get(table[k], '?')}" if k < len(table) else str(k) for k in keys)


def print_text(i: dict, show_rows: bool) -> None:
    hx = lambda v: f"0x{v:X}"  # noqa: E731
    print(f"== {i['file']}")
    print(f"  version      {i['version']} (board {i['board']})")
    print(f"  sha256       {i['sha256']} ({'stock ' + i['stock'] if i['stock'] else 'not a listed stock image'})")
    print(f"  USB          {i['usb']} {i['product']!r}")
    print(f"  size         {hx(i['size'])}, {i['free_bytes']} bytes free up to 0x8000")
    print(f"  family       {i['family']}")
    print(f"  init table   {hx(i['init_table'])}: {' '.join(hx(f) for f in i['init_fns'])}")
    print(f"  effect table {hx(i['effect_table'])}: {' '.join(hx(f) for f in i['effect_fns'])}")
    print(f"  Rainbow      entry {hx(i['rainbow_entry'])}, worker {hx(i['rainbow_worker'])}")
    print(f"  framebuffer  {hx(i['framebuffer'])} ({i['key_count']} keys x RGB)")
    sectors = i["spi_profile_sectors_at"]
    print(f"  profiles     state {hx(i['profile_state'])}, record {hx(i['profile_record_size'])}, "
          f"SPI sector table {hx(sectors) if sectors else '?'}")
    print(f"  rows         {[len(r) for r in i['rows']]} from {i['row_source']}")
    if show_rows:
        layout = (i["board"] or "")[-8:-6]  # "Pro88_H0.01" -> "88"
        for n, row in enumerate(i["rows"]):
            print(f"    {n}: {key_names(layout, row)}")
    for note in i["notes"]:
        print(f"  note         {note}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", type=Path, nargs="+")
    ap.add_argument("--rows", action="store_true", help="list each row's keys")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()
    sums, out, status = firmware.load_sums(SUMS), [], 0
    for path in args.images:
        try:
            out.append(describe(path, sums))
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
