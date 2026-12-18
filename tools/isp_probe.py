"""Read-only probe of the Nuvoton ISP (LDROM) bootloader on a DREVO BladeMaster.

Run it, then unplug and re-plug the keyboard. It connects during the bootloader's start-up
window and reads the loader version, chip ID and CONFIG words. Then it sends RUN_APROM, which
starts the normal firmware unchanged. The session it opens is read-only: swordsman.isp refuses
erase and write commands unless a session is created with allow_write=True.

    python tools/isp_probe.py
    python tools/isp_probe.py --dry-run    # print the packets only, touch nothing
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swordsman import isp  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print packets, touch nothing")
    ap.add_argument("--wait", type=float, default=60, help="seconds to wait for the bootloader")
    args = ap.parse_args()

    if args.dry_run:
        seq = [(isp.CMD_CONNECT, b""), (isp.CMD_SYNC_PACKNO, struct.pack("<I", 3)), (isp.CMD_GET_FWVER, b""),
               (isp.CMD_GET_DEVICEID, b""), (isp.CMD_READ_CONFIG, b""), (isp.CMD_RUN_APROM, b"")]
        for i, (cmd, pl) in enumerate(seq):
            p = isp.build_packet(cmd, 1 + 2 * i, pl)
            print(f"0x{cmd:02X}: {p[:12].hex(' ')} ... checksum {isp.checksum(p):04X}")
        return 0

    print(f"Waiting up to {args.wait:.0f}s for the bootloader (HID {isp.ISP_VID:04X}:{isp.ISP_PID:04X}).")
    print("Unplug the keyboard, then plug it back in now.")
    got = isp.wait_and_connect(args.wait)
    if got is None:
        print("\nThe bootloader never appeared.")
        return 1
    dev, s = got
    try:
        info = s.info()
        print(f"\nconnected (report sizes out={dev.out_len} in={dev.in_len})")
        print(f"ISP loader version = 0x{info['loader_version']:02X}")
        print(f"device ID          = 0x{info['device_id']:08X}")
        print("\n".join(isp.describe_config(info["config0"], info["config1"])))
        s.run_aprom()
        print("\nsent RUN_APROM: the keyboard should now start its normal firmware.")
    finally:
        dev.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
