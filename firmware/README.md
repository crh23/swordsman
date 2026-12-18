# BladeMaster PRO / TE firmware

This folder and the tools next to it are for people who want to study or modify the firmware of
DREVO BladeMaster PRO and TE keyboards:

- [`tools/extract_firmware.py`](../tools/extract_firmware.py) gets the stock images out of DREVO's
  own updaters.
- [`tools/firmware_info.py`](../tools/firmware_info.py) shows where the main structures are in any
  image.
- [`tools/isp_probe.py`](../tools/isp_probe.py) and [`tools/isp_flash.py`](../tools/isp_flash.py)
  talk to the keyboard's bootloader to identify the chip and to flash an image.
- [NOTES.md](NOTES.md) describes the hardware and the firmware's design.

**The firmware images are not in this repository.** They are DREVO's copyrighted work. You
download DREVO's updaters yourself and extract the images locally. The extractor reads the files
and never runs them.

## Getting the stock images

DREVO published its updates as release assets on
[github.com/daids/customer/releases](https://github.com/daids/customer/releases). The keyboard
updaters there contain these images:

| Image | Keyboard | Found in |
|---|---|---|
| `Pro87_H0.01_S2.03.bin` | BladeMaster PRO 87 | `kb_bm_pro_87_fwversion/DrevoFirmware.zip`, `Drevo_upgrade/upgrade.zip`, both Mac zips |
| `Pro88_H0.01_S2.03.bin` | BladeMaster PRO 88 (ISO) | `kb_bm_pro_88_fwversion/DrevoFirmware.zip`, `Drevo_upgrade/upgrade.zip`, both Mac zips |
| `Pro91_H0.01_S2.03.bin` | BladeMaster PRO 91 (JIS) | `kb_bm_pro_91_fwversion/DrevoFirmware.zip`, `Drevo_upgrade/upgrade.zip`, both Mac zips |
| `TE87_H0.11_S1.15.bin` | BladeMaster TE 87 | `kb_bm_te_87_fwversion/DrevoFirmware.zip`, both Mac zips |
| `TE88_H0.11_S1.15.bin` | BladeMaster TE 88 (ISO) | `kb_bm_te_88_fwversion/DrevoFirmware.zip`, both Mac zips |
| `TE91_H0.11_S1.15.bin` | BladeMaster TE 91 (JIS) | `kb_bm_te_91_fwversion/DrevoFirmware.zip`, both Mac zips |
| `TE87_H1.00_S1.02.bin` | BladeMaster "TS 87": a TE 87 on a newer board (H1.00) | `kb_bm_se_87_fwversion/DrevoFirmware.zip` |
| `Pro91_H0.01_S1.66.bin` | PRO 91, older beta | `kb_bm_pro_91_fwversion_beta/DrevoFirmware.zip` |
| `TE87_H0.11_S1.12.bin` | TE 87, older beta | `kb_bm_te_87_fwversion_beta/DrevoFirmware.zip` |

The quickest way to get all six current images is `mac_keyboardfirmware/KeyboardFirmware.zip`
(about 250 KB). It works on Windows too: the Mac app simply carries the raw images as
`bm_*_update.bin`.

Extract with:

    python tools/extract_firmware.py path\to\KeyboardFirmware.zip path\to\DrevoFirmware.zip ...

The extractor accepts any of the zips above, a `DrevoFirmware.exe` / `*-Layout.exe` updater, or a
raw image. It writes an image into this folder only if the image's SHA-256 is listed in
[SHA256SUMS](SHA256SUMS), and names it after that entry. It also recognises each of the
downloads above by hash and says what it is.

Not available:

- **Older PRO versions** (S1.38, S1.45, S2.00, ...). The early-2019 updaters
  (`DREVO_Update_20190108`, `DREVO_Update_20190118`) are packed with VMProtect, so their images
  cannot be extracted without running them. The extractor says so and skips them.
- **Wireless dongle firmware.** The `DREVO WIRELESS Update` tool downloads its firmware
  separately; none of the packages contain it.

## About the images

- Each image is a raw ARM Cortex-M0 (Thumb) program for the keyboard's Nuvoton NUC121, loaded at
  address 0x00000000.
- Word 0 is the initial stack pointer (0x2000xxxx). Word 1 is the reset vector: 0xD5 in PRO
  images, 0x181 in TE images.
- A version string such as `Pro88_H0.01_S2.03` or `TE87_H0.11_S1.15_190531154225` is embedded
  near the end. The keyboard reports the same string over the `05 F4` command
  (`python -m swordsman info`).
  - The part before the software version (`Pro88_H0.01`, `TE87_H1.00`) is the model and board
    revision.
  - An image should only be flashed to a keyboard reporting the same model and board revision.
- In the Windows updaters, the image is the PE resource of type "BIN", id 136.

To see where an image's main structures are:

    python tools/firmware_info.py firmware\TE88_H0.11_S1.15.bin --rows

This prints the free space, the lighting mode tables, the Rainbow effect, the key framebuffer,
the profile state and which keys are in which physical row, all found from the image itself.
It analyses stock images. A patched image whose effect table has been changed may not be
recognised.

## Flashing

The PRO 88 starts a Nuvoton ISP bootloader (USB HID 0416:3F00) for a moment every time it is
plugged in. DREVO's updater uses it, and so does `isp_flash.py`. The TE updaters are builds of
the same program, so the TE keyboards very probably work the same way, but this is unconfirmed.

1. Identify the chip first. Run this, then re-plug the keyboard:

       python tools/isp_probe.py

   It reads the bootloader version, chip ID and configuration, then starts the normal firmware
   again. It never writes. On a PRO 88 it reports device ID 0x00012105 (NUC121SC2AE) and a
   configuration that boots the bootloader first. **Only the PRO 88 has been checked.** If your
   keyboard reports a different chip ID, pass that ID to `isp_flash.py` with `--device-id`
   only if you are confident it is the same family of chip.

2. Check, then flash:

       python tools/isp_flash.py firmware\IMAGE.bin
       python tools/isp_flash.py firmware\IMAGE.bin --yes

   Before erasing anything it:
   - checks the image's size and vector table;
   - asks the connected keyboard for its version string and refuses if the model or board
     revision differs from the image's;
   - refuses an image that is not a listed stock image unless you pass `--modified`. In that
     case it first lists the byte ranges that differ from the stock image of the same version,
     if you have extracted it.
   - Once connected to the bootloader, it checks the chip ID and boot configuration.
   - It erases and programs the firmware area, and starts the new firmware only if the
     bootloader's checksum of what it wrote matches the image.

Profiles, remaps and colours live on a separate SPI flash chip, so flashing does not touch them.

### Recovery

The bootloader (in the chip's LDROM) is never erased by these tools, and it runs at every
plug-in. If a flashed image misbehaves, or a flash is interrupted, re-plug the keyboard and flash
the stock image for it. A keyboard with broken firmware may not answer the version query, so skip
that check:

    python tools/isp_flash.py firmware\Pro88_H0.01_S2.03.bin --yes --no-board-check

Flashing a modified image through the bootloader has been done on a PRO 88. Recovering from a broken or interrupted flash has **not** been tested. It is expected to work
because the bootloader runs before the application, but this is inferred, not observed.

## Modifying the firmware

[NOTES.md](NOTES.md) describes the lighting pipeline and how to add code to an image ("Writing a
patch"). The short version:

- New code goes in the free space after the image.
- You redirect one entry of the effect table to it.
- Your code calls the original effect, then changes the key framebuffer.
- `firmware_info.py` gives every address you need, for any of the images above.
- Flash the result with `isp_flash.py --modified`.
