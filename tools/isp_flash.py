"""Flash a firmware image to a BladeMaster PRO/TE keyboard through its Nuvoton ISP bootloader.

Safety checks before anything is erased:
  - the image is at most 32 KB (the NUC121's APROM), a multiple of 4 bytes, and has a plausible
    Cortex-M vector table (stack pointer in the 8 KB SRAM, Thumb reset vector inside the image);
  - the image carries a version string such as `Pro88_H0.01_S2.03`. If it is not a stock image
    listed in firmware/SHA256SUMS you must pass --modified; the bytes that differ from the stock
    image of the same version are listed first, if that stock image is in firmware/;
  - the connected keyboard reports the same model and board revision (`Pro88_H0.01`, `TE87_H1.00`,
    ...) as the image. If no keyboard answers, for example because its firmware is broken, pass
    --no-board-check after making sure you have the right image;
  - the bootloader reports the expected chip (device ID 0x00012105, NUC121SC2AE, by default) and
    CONFIG0 boots from LDROM, so the bootloader runs on every plug-in and a failed flash can be
    redone.
After programming, the 16-bit sum of the flash the bootloader read back must equal the image's
sum. Only then is RUN_APROM sent.

Recovery: if anything goes wrong, re-plug and flash the stock image for your keyboard, e.g.
    python tools/isp_flash.py firmware/Pro88_H0.01_S2.03.bin --yes --no-board-check

Usage:
    python tools/isp_flash.py IMAGE.bin            # checks only
    python tools/isp_flash.py IMAGE.bin --yes      # checks, then flash
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swordsman import firmware, isp  # noqa: E402

FIRMWARE_DIR = ROOT / "firmware"
SUMS = FIRMWARE_DIR / "SHA256SUMS"
DEFAULT_DEVICE_ID = 0x00012105   # NUC121SC2AE, read from a PRO 88


def load_sums(path: Path = SUMS) -> dict[str, str]:
    if not path.exists():
        return {}
    return {d.lower(): n.lstrip("*") for d, n in (l.split(maxsplit=1) for l in path.read_text().splitlines() if l.strip())}


def stock_name_for(version: firmware.Version) -> str:
    """firmware/ file name of the stock image with this version (build timestamps dropped)."""
    return f"{version.model}_{version.hw}_{version.sw}.bin"


def changed_ranges(a: bytes, b: bytes, gap: int = 4) -> list[tuple[int, int]]:
    """[(start, end_exclusive)] where a and b differ, including any length difference."""
    n = max(len(a), len(b))
    diffs = [i for i in range(n) if i >= len(a) or i >= len(b) or a[i] != b[i]]
    ranges: list[list[int]] = []
    for i in diffs:
        if ranges and i - ranges[-1][1] <= gap:
            ranges[-1][1] = i + 1
        else:
            ranges.append([i, i + 1])
    return [(s, e) for s, e in ranges]


def inspect_image(img: bytes, sums: dict[str, str], stock_dir: Path = FIRMWARE_DIR) -> dict:
    version = firmware.find_version(img)
    info = {"version": version, "stock": sums.get(hashlib.sha256(img).hexdigest()), "base": None, "ranges": None}
    if version and not info["stock"]:
        base = stock_dir / stock_name_for(version)
        if base.exists() and sums.get(hashlib.sha256(base.read_bytes()).hexdigest()) == base.name:
            info["base"] = base
            info["ranges"] = changed_ranges(base.read_bytes(), img)
    return info


def check_image(img: bytes, info: dict, allow_modified: bool) -> list[str]:
    problems = firmware.vector_problems(img)
    if info["version"] is None:
        problems.append("image has no BladeMaster version string, so it cannot be matched to a keyboard")
    elif not info["stock"] and not allow_modified:
        problems.append("image is not a listed stock image; pass --modified if you mean to flash a modified image")
    return problems


def board_problem(image_version: firmware.Version, reported: str | None) -> str | None:
    """None if a keyboard reporting `reported` may take this image."""
    if reported is None:
        return ("no keyboard answered, so the image cannot be matched to it. Pass --no-board-check if you "
                "are sure the image is for this keyboard (e.g. when recovering from a broken flash)")
    kb = firmware.parse_version_string(reported)
    if kb is None:
        return f"the keyboard reports {reported!r}, which is not a version string this tool understands"
    if kb.board != image_version.board:
        return (f"the keyboard is a {kb.board} ({reported}) but the image is for {image_version.board}. "
                f"Flashing another model's or board revision's image can leave the keys or LEDs wrongly wired")
    return None


def keyboard_version() -> str | None:
    """Firmware string of the first connected keyboard (normal firmware, not the bootloader)."""
    try:
        from swordsman.device import Keyboard, find_keyboards
        boards = find_keyboards()
        if not boards:
            return None
        with Keyboard(*boards[0]) as kb:
            return kb.firmware
    except Exception as e:  # noqa: BLE001 - any failure here just means "could not ask"
        print(f"  (could not read the keyboard's firmware version: {e})")
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", type=Path)
    ap.add_argument("--yes", action="store_true", help="required: confirm erasing and reprogramming APROM")
    ap.add_argument("--modified", action="store_true", help="allow an image that is not a listed stock image")
    ap.add_argument("--no-board-check", action="store_true",
                    help="skip matching the image to the connected keyboard's model and board revision")
    ap.add_argument("--device-id", type=lambda s: int(s, 0), default=DEFAULT_DEVICE_ID,
                    help=f"chip ID the bootloader must report (default 0x{DEFAULT_DEVICE_ID:08X}). Change it only "
                         f"after tools/isp_probe.py has shown your keyboard's ID")
    ap.add_argument("--wait", type=float, default=120, help="seconds to wait for the re-plug")
    args = ap.parse_args()

    img = args.image.read_bytes()
    sums = load_sums()
    info = inspect_image(img, sums)
    version = info["version"]
    print(f"image   {args.image} ({len(img)} bytes)")
    print(f"sha256  {hashlib.sha256(img).hexdigest()}")
    print(f"sum16   0x{isp.checksum(img):04X}")
    print(f"version {version.text if version else '(none)'}")
    if info["stock"]:
        print(f"stock   yes: {info['stock']}")
    elif info["ranges"] is not None:
        shown = ", ".join(f"0x{s:X}-0x{e - 1:X}" for s, e in info["ranges"][:12])
        more = f" (+{len(info['ranges']) - 12} more)" if len(info["ranges"]) > 12 else ""
        print(f"stock   no: differs from {info['base'].name} at {shown}{more}")
    else:
        print("stock   no (and no stock image of this version in firmware/ to compare with)")

    problems = check_image(img, info, args.modified)
    if version and not args.no_board_check and not problems:
        reported = keyboard_version()
        print(f"keyboard reports {reported!r}" if reported else "keyboard not found")
        problem = board_problem(version, reported)
        if problem:
            problems.append(problem)
    if problems:
        print("refusing to flash:\n  " + "\n  ".join(problems))
        return 2
    if not args.yes:
        print("image checks passed. Re-run with --yes to erase and program the keyboard.")
        return 0

    recover = f"python tools/isp_flash.py firmware/{stock_name_for(version)} --yes --no-board-check"
    print("\nUnplug the keyboard, then plug it back in now.")
    got = isp.wait_and_connect(args.wait, allow_write=True)
    if got is None:
        print("The bootloader never appeared; nothing was changed.")
        return 1
    dev, s = got
    try:
        chip = s.info()
        print(f"loader 0x{chip['loader_version']:02X}, device ID 0x{chip['device_id']:08X}, "
              f"CONFIG0 0x{chip['config0']:08X}")
        if chip["device_id"] != args.device_id or (chip["config0"] >> 7) & 1:
            print("unexpected chip or boot configuration; nothing was changed. Starting normal firmware.")
            s.run_aprom()
            return 3

        def progress(done, total):
            print(f"\r  programming {done * 100 // total:3d}%", end="", flush=True)

        print("erasing APROM and programming (this erases the current firmware)...")
        try:
            device_sum = s.update_aprom(img, progress)
        except Exception as e:  # noqa: BLE001 - report and point at recovery
            print(f"\nFLASH FAILED: {e}")
            print(f"The firmware is now incomplete. Re-plug the keyboard and flash the stock image:\n  {recover}")
            return 4
        print()
        if device_sum != isp.checksum(img):
            print(f"VERIFY FAILED: device flash sum 0x{device_sum:04X} != image sum 0x{isp.checksum(img):04X}.")
            print(f"Not starting the firmware. Re-plug and flash again, or flash the stock image:\n  {recover}")
            return 5
        print(f"verified: device flash sum 0x{device_sum:04X} matches the image.")
        s.run_aprom()
        print("sent RUN_APROM: the keyboard is starting the new firmware.")
        return 0
    finally:
        dev.close()


if __name__ == "__main__":
    sys.exit(main())
