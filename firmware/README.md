# BladeMaster PRO / TE firmware

Notes from modifying the keyboard's firmware, and some useful tools. The firmware images
themselves aren't included (copyright), but are available online (see below).
[NOTES.md](NOTES.md) describes the hardware and firmware.

The flashing process described here has only been tested on the PRO 88. The keyboard's
bootloader does support recovery from a bad flash, but that hasn't been tested, so proceed at your
own risk.

## Get the stock images

DREVO's firmware updaters can be found in the releases of
[github.com/daids/customer](https://github.com/daids/customer/releases), a personal GitHub
account that DPC 1.1.1.9's own updater downloads from. The easiest is the Mac updater,
[`KeyboardFirmware.zip`](https://github.com/daids/customer/releases/download/mac_keyboardfirmware/KeyboardFirmware.zip)
(250 KB): it holds the six current images as plain files, so it works on any OS.

```powershell
python tools/extract_firmware.py KeyboardFirmware.zip
```

| Image | Keyboard | Also in these releases (tag names) |
|---|---|---|
| `Pro87_H0.01_S2.03.bin` | PRO 87 | `kb_bm_pro_87_fwversion`, `Drevo_upgrade` |
| `Pro88_H0.01_S2.03.bin` | PRO 88 (ISO) | `kb_bm_pro_88_fwversion`, `Drevo_upgrade` |
| `Pro91_H0.01_S2.03.bin` | PRO 91 (JIS) | `kb_bm_pro_91_fwversion`, `Drevo_upgrade` |
| `TE87_H0.11_S1.15.bin` | TE 87 | `kb_bm_te_87_fwversion` |
| `TE88_H0.11_S1.15.bin` | TE 88 (ISO) | `kb_bm_te_88_fwversion` |
| `TE91_H0.11_S1.15.bin` | TE 91 (JIS) | `kb_bm_te_91_fwversion` |
| `TE87_H1.00_S1.02.bin` | TS 87 (a TE 87 on board H1.00) | `kb_bm_se_87_fwversion` only |
| `Pro91_H0.01_S1.66.bin` | PRO 91, older beta | `kb_bm_pro_91_fwversion_beta` only |
| `TE87_H0.11_S1.12.bin` | TE 87, older beta | `kb_bm_te_87_fwversion_beta` only |

The extractor takes any of these zips, an updater `.exe` or a raw image. It writes only images
listed in [SHA256SUMS](SHA256SUMS), which records each stock image's hash. Older PRO versions are in the early-2019 updaters, which are
packed with VMProtect and can't be extracted. Wireless dongle firmware isn't in any package.

## Inspect an image

```powershell
python tools/firmware_info.py firmware\TE88_H0.11_S1.15.bin --rows
```

This prints the free space, the lighting mode tables, the Rainbow effect's address, the key
framebuffer, the profile state and the key rows, all found from the image itself.
[NOTES.md](NOTES.md) explains each of these. It works on stock images, not patched ones.

An image is a raw Cortex-M0 program loaded at address 0. Its version string, such as
`TE87_H0.11_S1.15_190531154225`, is what the keyboard reports to `python -m swordsman info`.
The first two parts are the model and board revision (`H`), the third is the firmware version
(`S`), and an image must only go on a keyboard
that reports the same.

## Flash

On every plug-in the keyboard briefly runs a Nuvoton ISP bootloader (USB HID 0416:3F00). This is
confirmed on the PRO 88 only. The TE updaters use the same program, so the TE boards very probably
work the same way.

The bootloader is only reachable for a moment after the keyboard is plugged in, so both scripts
print "Unplug the keyboard, then plug it back in now" and wait for that (120 seconds by default,
`--wait` changes it).

1. Check the chip (read-only). Run this, then unplug and re-plug the keyboard:

   ```powershell
   python tools/isp_probe.py
   ```

   A PRO 88 reports device ID 0x00012105 (NUC121SC2AE). If yours reports a different ID,
   `isp_flash.py` refuses unless you pass the ID the probe reported with `--device-id`. Only do
   that if it is the same chip family.

2. Check the image, then flash it. Without `--yes` this is a dry run: it checks the image and
   changes nothing. With `--yes` it asks you to re-plug the keyboard, then erases and
   reprograms the firmware:

   ```powershell
   python tools/isp_flash.py firmware\IMAGE.bin
   python tools/isp_flash.py firmware\IMAGE.bin --yes
   ```

   The flasher refuses an image for a different model or board revision than the connected
   keyboard reports (`--no-board-check` skips that check). It also refuses an image that is not
   a listed stock image unless you pass `--modified`, and then shows which bytes differ from
   stock.

The tools use the same USB code as swordsman. Flashing is tested on Windows only; on Linux and
macOS it is EXPERIMENTAL. On Linux, install the udev rule from the main README. If the probe keeps
saying the window was missed, try `sudo`, since udev may grant access too late. A failed flash
leaves the bootloader intact, so the keyboard can still be reflashed, from Windows if need be.

Profiles, remaps and colours are on a separate SPI flash chip, so flashing doesn't touch them.

**Recovery.** If an image misbehaves, re-plug the keyboard and flash the stock image, with
`--no-board-check` (which skips the check that the keyboard and image match) in case the broken
firmware can't answer the version query. These tools can't
erase the bootloader, so this should work, but it hasn't been tested. Flashing a modified image
has been done on a PRO 88.

## Modify

Put new code in the free space after the image, and point one entry of the effect table (the
list of lighting-effect functions) at it. Your code calls the original effect, then changes the
key framebuffer (the per-key colours the effect has just drawn). The PRO images have only 72–284
bytes free, the TE images about 3 KB. `firmware_info.py` gives
the addresses for every image. See "Writing a patch" in [NOTES.md](NOTES.md).
