"""Extract stock BladeMaster PRO/TE firmware images from DREVO's own updaters.

The firmware is DREVO's copyrighted work and is not included in this repository. Download one of
DREVO's updater packages yourself (see firmware/README.md), then run:

    python tools/extract_firmware.py path/to/DrevoFirmware.zip [more files...]

Accepted inputs, as downloaded or unpacked:
  - a Windows keyboard updater (`DrevoFirmware.exe`, `*-Layout.exe`): the image is its PE resource
    of type "BIN", id 136;
  - DREVO's `upgrade.zip`, a `DrevoFirmware.zip`, or the Mac `KeyboardFirmware.zip` /
    `drevo-firmware-upgrade.zip` (whose `bm_*_update.bin` files are the raw images);
  - a raw image `.bin`.
Nothing is executed. An image is written to firmware/ only if its SHA-256 is listed in
firmware/SHA256SUMS, and it is named after that entry. With --allow-unknown, an image that is not
listed but looks valid is written as `<version string>_unverified.bin`.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from swordsman import firmware  # noqa: E402

FIRMWARE_DIR = ROOT / "firmware"
SUMS = FIRMWARE_DIR / "SHA256SUMS"

RESOURCE_TYPE = "BIN"
RESOURCE_ID = 136

# Release assets on github.com/daids/customer (DREVO's update channel), as of 2026-12-18.
KNOWN_DOWNLOADS = {
    "506f79d1d39cf8ed50ec4d9f9c4f3295ca844062c36b7dfeacdcd7528b891365": "Drevo_upgrade/upgrade.zip (PRO 87/88/91 S2.03)",
    "930da64301ff8866eeb01691f7eef8bdd7527475e1b909d90ed45af8217121de": "kb_bm_pro_87_fwversion/DrevoFirmware.zip (PRO 87 S2.03)",
    "753d77b2ab050e7db4088d6a94dd6e395a4cfcb2826c94984c610ca439ab8041": "kb_bm_pro_87_fwversion_beta/DrevoFirmware.zip (PRO 87 S2.03)",
    "0b2254b9b5428c3222d1d89aa046f2508f6abf9fda6efd831d1ed7b470c37552": "kb_bm_pro_88_fwversion/DrevoFirmware.zip (PRO 88 S2.03)",
    "83b0554041c74b9853d4e425e232c43093220a87b1153349a9706522518dd284": "kb_bm_pro_88_fwversion_beta/DrevoFirmware.zip (PRO 88 S2.03)",
    "87f1fa45762899241703ea76bb8ccd92745ce74db3df50e5a3a56a29c087d515": "kb_bm_pro_91_fwversion/DrevoFirmware.zip (PRO 91 S2.03)",
    "3ecef3e148a3112bae20a88addbf298aba9412182bb9500bff74dfd25002d335": "kb_bm_pro_91_fwversion_beta/DrevoFirmware.zip (PRO 91 S1.66)",
    "65674522371664368a11af0cca39763691f73dad0c6504c42d88835a7db0eece": "kb_bm_te_87_fwversion/DrevoFirmware.zip (TE 87 S1.15)",
    "717cd271f423816f20d3dfb83023dfe319253cd27ca21c1633f471ee15a7a222": "kb_bm_te_87_fwversion_beta/DrevoFirmware.zip (TE 87 S1.12)",
    "6e39a58b0d06c315706d8fcb3b5f7a6f3d20f325df6940eb589ee7c7a6016f26": "kb_bm_te_88_fwversion/DrevoFirmware.zip (TE 88 S1.15)",
    "dd1a2020e2f134f6c168209f69b7c3b180614c915e518fcd12b9f2459acca213": "kb_bm_te_91_fwversion/DrevoFirmware.zip (TE 91 S1.15)",
    "6867fef5ebda0e71813e5cbc43d6e44ab6f00c54f8bec905e310d94a1f11746c": "kb_bm_se_87_fwversion/DrevoFirmware.zip (TS 87, board H1.00, S1.02)",
    "09f5d64845e3b0efa14fc0d9a8dcca34dc5d3974b1bd293e24b9bea4c6da4664": "mac_keyboardfirmware/KeyboardFirmware.zip (Mac: PRO S2.03 + TE S1.15)",
    "7ba314b57dad6aeb35adca2e7b04cd25114548c6aa54d870ea0ae1e2d2f99118": "drevo_mac_update/drevo-firmware-upgrade.zip (Mac: PRO S2.03 + TE S1.15)",
    "01014f788587ddc5158f32fa4b2b4aaf6c276c64da7b1738a2b8b4b7b58c4f08": "DREVO_Update_20190108/upgrade.zip (updater is packed: no extractable image)",
    "173228d748959a9dc371c7cac89fb817f226405efb3c4c3ce19341007f31aa48": "DREVO_Update_20190118/upgrade.zip (updaters are packed: no extractable image)",
}


class PEError(ValueError):
    pass


def _pe_layout(pe: bytes) -> tuple[int, list[tuple[bytes, int, int, int, int]]]:
    """(offset of the data directories, [(name, va, vsize, raw_ptr, raw_size)])."""
    if pe[:2] != b"MZ":
        raise PEError("not a PE file (no MZ header)")
    nt = struct.unpack_from("<I", pe, 0x3C)[0]
    if pe[nt:nt + 4] != b"PE\0\0":
        raise PEError("not a PE file (no PE signature)")
    nsections, opt_size = struct.unpack_from("<H12xH", pe, nt + 6)
    opt = nt + 24
    magic = struct.unpack_from("<H", pe, opt)[0]
    dd = opt + {0x10B: 96, 0x20B: 112}.get(magic, -1)
    if dd < opt:
        raise PEError(f"unknown optional header magic 0x{magic:X}")
    sections = []
    for i in range(nsections):
        s = opt + opt_size + 40 * i
        vsize, va, raw_size, raw_ptr = struct.unpack_from("<IIII", pe, s + 8)
        sections.append((pe[s:s + 8].rstrip(b"\0"), va, vsize, raw_ptr, raw_size))
    return dd, sections


def _rva_to_offset(sections, rva: int) -> int:
    for _, va, vsize, raw_ptr, raw_size in sections:
        if va <= rva < va + max(vsize, raw_size):
            return raw_ptr + (rva - va)
    raise PEError(f"RVA 0x{rva:X} is not inside any section")


def find_resource(pe: bytes, rtype: str | int, rid: str | int) -> bytes:
    """Return the data of resource (rtype, rid), first language, from a PE file's bytes."""
    dd, sections = _pe_layout(pe)
    rsrc_rva, _ = struct.unpack_from("<II", pe, dd + 2 * 8)
    if not rsrc_rva:
        raise PEError("file has no resources")
    base = _rva_to_offset(sections, rsrc_rva)

    def entries(dir_off: int):
        named, ids = struct.unpack_from("<HH", pe, base + dir_off + 12)
        for k in range(named + ids):
            name, target = struct.unpack_from("<II", pe, base + dir_off + 16 + 8 * k)
            if name & 0x80000000:
                p = base + (name & 0x7FFFFFFF)
                n = struct.unpack_from("<H", pe, p)[0]
                key: str | int = pe[p + 2:p + 2 + 2 * n].decode("utf-16-le")
            else:
                key = name & 0xFFFF
            yield key, target

    def child(dir_off: int, want: str | int) -> int:
        for key, target in entries(dir_off):
            if (key.upper() == want.upper()) if isinstance(key, str) and isinstance(want, str) else key == want:
                if not target & 0x80000000:
                    raise PEError("resource tree is malformed")
                return target & 0x7FFFFFFF
        raise PEError(f"no resource {want!r}")

    lang_dir = child(child(0, rtype), rid)
    for _, target in entries(lang_dir):
        if target & 0x80000000:
            raise PEError("resource tree is malformed")
        data_rva, size = struct.unpack_from("<II", pe, base + target)
        off = _rva_to_offset(sections, data_rva)
        if off + size > len(pe):
            raise PEError("resource data runs past the end of the file")
        return pe[off:off + size]
    raise PEError("resource has no language entry")


def image_from_exe(pe: bytes) -> bytes:
    try:
        return find_resource(pe, RESOURCE_TYPE, RESOURCE_ID)
    except PEError as e:
        try:
            packed = any(name.startswith(b".vmp") for name, *_ in _pe_layout(pe)[1])
        except (PEError, struct.error):
            packed = False
        if packed:
            raise PEError("no BIN resource; this updater is packed with VMProtect, so its image "
                          "cannot be extracted without running it (not supported)") from e
        raise


def load_sums(path: Path = SUMS) -> dict[str, str]:
    sums = {}
    for line in path.read_text().splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            sums[digest.lower()] = name.lstrip("*")
    return sums


def candidates(path: Path) -> list[tuple[str, bytes]]:
    """(label, image bytes or an error string) for every firmware image found in a file."""
    found: list[tuple[str, bytes | str]] = []

    def from_member(label: str, data: bytes) -> None:
        low = label.lower()
        if low.endswith(".exe"):
            try:
                found.append((label, image_from_exe(data)))
            except (PEError, struct.error) as e:
                found.append((label, str(e)))
        elif low.endswith(".bin") and firmware.find_version(data) and not firmware.vector_problems(data):
            found.append((label, data))

    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                n = info.filename
                if info.is_dir() or "__MACOSX/" in n or ".vshost." in n.lower():
                    continue
                if re.search(r"(?i)\.(exe|bin)$", n) and not re.search(r"(?i)(webkit|wireless|dfu|upgradeassistant)", n):
                    from_member(f"{path.name}:{n}", z.read(info))
    else:
        data = path.read_bytes()
        if data[:2] == b"MZ":
            from_member(path.name if path.name.lower().endswith(".exe") else path.name + ".exe", data)
        else:
            from_member(path.name if path.name.lower().endswith(".bin") else path.name + ".bin", data)
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sources", type=Path, nargs="+", help="DREVO updater zip/exe, or a raw image")
    ap.add_argument("-o", "--outdir", type=Path, default=FIRMWARE_DIR)
    ap.add_argument("--allow-unknown", action="store_true",
                    help="also write valid-looking images that are not in SHA256SUMS")
    args = ap.parse_args()

    sums = load_sums()
    args.outdir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    unknown = errors = 0
    for source in args.sources:
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        print(f"{source.name}: sha256 {digest}")
        if digest in KNOWN_DOWNLOADS:
            print(f"  known download: {KNOWN_DOWNLOADS[digest]}")
        found = candidates(source)
        if not found:
            print("  no keyboard updater or firmware image found in this file")
            errors += 1
        for label, img in found:
            short = label.split(":", 1)[-1]
            if isinstance(img, str):
                print(f"  {short}: {img}")
                errors += 1
                continue
            h = hashlib.sha256(img).hexdigest()
            version = firmware.find_version(img)
            if h in written:
                print(f"  {short}: same image as {written[h].name}")
                continue
            if h in sums:
                out = args.outdir / sums[h]
            elif args.allow_unknown and version and not firmware.vector_problems(img):
                out = args.outdir / f"{version.text}_unverified.bin"
            else:
                print(f"  {short}: image {version.text if version else '(no version string)'} with sha256 {h} "
                      f"is not in {SUMS.name}; not written (see --allow-unknown)")
                unknown += 1
                continue
            out.write_bytes(img)
            written[h] = out
            shown = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
            print(f"  {short}: wrote {shown} ({len(img)} bytes, {'verified' if h in sums else 'NOT verified'})")

    if unknown:
        print(f"\n{unknown} image(s) are not in {SUMS.name}: probably a firmware version nobody has listed yet.")
    return 0 if written and not unknown else 1


if __name__ == "__main__":
    sys.exit(main())
