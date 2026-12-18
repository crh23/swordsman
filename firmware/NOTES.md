# BladeMaster PRO / TE firmware: reverse-engineering notes

These notes come from static analysis of the stock images listed in [README.md](README.md),
mainly `Pro88_H0.01_S2.03` in Ghidra 12.2. They also draw on a byte-level comparison of all nine
images that can be extracted, which `tools/firmware_info.py` and `swordsman/firmware.py` automate.
Addresses are flash offsets unless they start with `0x2000`, which are RAM.

## MCU and board

- **MCU: Nuvoton NUC121SC2AE (Cortex-M0).**
  - Confirmed on a PRO 88 with `tools/isp_probe.py`, which read the bootloader's device ID
    0x00012105.
  - Nuvoton's ISPTool tables list this part with 32 KB APROM, 4.5 KB LDROM, 8 KB SRAM and no
    data flash.
  - Every image (PRO and TE) starts with the same register-unlock sequence (0x59, 0x16, 0x88
    written to 0x50000100). They all use the same peripherals: GCR at 0x50000000, CLK at
    0x50000200, GPIO at 0x50004000, the USB device block at 0x40060000 and Timer0 at 0x40010000.
  - So the TE boards very probably use the same chip, but no TE keyboard has been probed.
- **Bootloader: Nuvoton's standard ISP-over-HID loader in LDROM.**
  - On a PRO 88 (read on hardware, 2026-12-18), the ISP loader (version 0x31) appears as HID
    0416:3F00 on every plug-in.
  - CONFIG0 = 0xF78FFF7F: CBS = 01, so the chip boots from LDROM, which then starts APROM.
    LOCK = 1, so flash is not locked.
  - CONFIG1 = 0x00007C00: data flash is disabled.
  - DREVO's Windows updater (`DrevoFirmware.exe`, the same program for PRO and TE) contains
    Nuvoton's `ISPLdCMD` class and opens HID 0416:3F00.
  - The application firmware never touches the flash controller (FMC, 0x5000C000), so it cannot
    switch itself into the bootloader. The updater's "Please re-plug the device" prompt fits an
    LDROM that runs at every power-up and waits briefly for an ISP connection.
  - Inference: an APROM update cannot overwrite the bootloader, so a bad application image
    should be recoverable by re-plugging and flashing the stock image again. This has not been
    tested.
- **USB:** VID 0x1A2C. The PID and product string are in each image's USB descriptors (see the
  table below). The TE 87 and the newer-board "TS 87" share PID 0xB51F; only their version
  strings (`TE87_H0.11_...` and `TE87_H1.00_...`) tell them apart.
- **Settings storage: external 2 MB SPI flash, not the MCU's internal flash.** Every image holds
  the same table of one pair of 4 KB sectors per profile:
  - profile 1: 0x1FD000 / 0x1FC000
  - profile 2: 0x1FB000 / 0x1FA000
  - profile 3: 0x1F9000 / 0x1F8000

## Two firmware families

All the images share one design. They have the same mode tables, the same Rainbow code and the
same framebuffer use. But they were built from two code bases:

| | PRO (H0.01) | TE / TS (H0.11, H1.00) |
|---|---|---|
| Size | 0x7EE4–0x7FB8, so 72–284 bytes free | 0x7334–0x74EC, so about 2.8–3.2 KB free |
| Startup | reset 0xD5; plain RW data | reset 0x181; Keil `__scatterload` with RW data compressed by `__decompress1` |
| Key framebuffer | 0x20000BA4 | 0x20000BA8 (S1.12: 0x20000B23, H1.00: 0x20000B58) |
| Profile record | 0x33 bytes | 0x43 bytes (H1.00: 0x45) |
| Row layout | 6 × 18 matrix of key indices in flash | first/last key index per row, in RAM |

Per image, as found by `tools/firmware_info.py`:

| Version | PID | Product | Size | Free | Effect table | Rainbow | Rainbow worker | Framebuffer | Profile state / record | Keys per row | Irregular rows |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Pro87_H0.01_S2.03 | B57E | PRO 87K | 0x7FB8 | 72 | 0x7B20 | 0x6700 | 0x670C | 0x20000BA4 | 0x20001624 / 0x33 | 16/17/17/13/13/11 | – |
| Pro88_H0.01_S2.03 | B58E | PRO 88K | 0x7FB8 | 72 | 0x7B1C | 0x66FC | 0x6708 | 0x20000BA4 | 0x20001628 / 0x33 | 16/17/17/13/14/11 | rows 2, 3 |
| Pro91_H0.01_S2.03 | B5BE | PRO 91K | 0x7F94 | 108 | 0x7AF0 | 0x66E8 | 0x66F4 | 0x20000BA4 | 0x20001648 / 0x33 | 16/17/17/14/14/13 | rows 1, 3 |
| Pro91_H0.01_S1.66 | B5BE | PRO 91K | 0x7EE4 | 284 | 0x7A40 | 0x6694 | 0x66A0 | 0x20000BA4 | 0x20001648 / 0x33 | 16/17/17/14/14/13 | rows 1, 3 |
| TE87_H0.11_S1.15 | B51F | TE 87K | 0x74EC | 2836 | 0x6D24 | 0x5B40 | 0x5B4C | 0x20000BA8 | 0x200019A0 / 0x43 | 16/17/17/13/13/11 | – |
| TE88_H0.11_S1.15 | B58F | TE 88K | 0x74DC | 2852 | 0x6D08 | 0x5B24 | 0x5B30 | 0x20000BA8 | 0x200019A4 / 0x43 | 16/17/17/13/14/11 | – |
| TE91_H0.11_S1.15 | B5BF | TE 91K | 0x74C0 | 2880 | 0x6CD8 | 0x5B30 | 0x5B3C | 0x20000BA8 | 0x200019C4 / 0x43 | 16/18/17/13/14/13 | – |
| TE87_H0.11_S1.12 | B51F | TE 87K | 0x749C | 2916 | 0x6CD4 | 0x5A68 | 0x5A74 | 0x20000B23 | 0x20001918 / 0x43 | 16/17/17/13/13/11 | – |
| TE87_H1.00_S1.02 | B51F | TS 87K | 0x7334 | 3276 | 0x6BC8 | 0x5A10 | 0x5A1C | 0x20000B58 | 0x20001950 / 0x45 | 16/17/17/13/13/11 | – |

How `swordsman/firmware.py` finds these:

- **Mode tables.** These are the first run of 18 Thumb pointers into the image: 9 mode-init
  functions, then 9 effect functions.
- **Rainbow.** This is effect entry 2. It is always a wrapper `push {r4,lr}; movs r0,#1; bl
  worker; pop {r4,pc}`.
- **Worker literals.** The worker's first PC-relative literal is the profile state and its
  second is the framebuffer. Its first `movs r2,#n` gives the profile record size.
- **PRO row data.** The worker also loads the address of the layout matrix, and compares key
  indices against the key count (`cmp r0,#N`), which is also the matrix's padding value.
- **TE row data.**
  - The worker instead calls small accessors. One of them is
    `ldr r1,=table; lsls r0,r0,#1; adds r0,r0,r1; bx lr`, and `table` is in RAM.
  - Its initial contents come from the image's compressed RW data. `firmware.py` locates that
    data from the `__scatterload` region table and decompresses it the same way the firmware's
    own startup code does.

## Physical rows

Key indices are mostly grouped by row, but not entirely:

- PRO 87 and every TE image: each row is a contiguous range of indices.
- **PRO 88 (ISO):** key 62 sits in row 2 and key 46 in row 3, presumably the ISO Enter and the
  key beside it.
- **PRO 91 (JIS):** key 29 sits in row 3.

So code that treats each row as one range of indices will put those keys in the wrong row on
PRO 88 and PRO 91. `firmware_info.py --rows` lists every row's keys in column order.

## Lighting pipeline (PRO 88 S2.03)

This was traced in `Pro88_H0.01_S2.03`. The mode tables, Rainbow, framebuffer, profile state and
rows have been located in every image (table above). The other addresses below are for this image
only; the same structure is expected in the others but they have not been mapped.

1. **Frame tick:** `FUN_00005c84`.
   - The profile state is at 0x20001628. The current profile is at +1, each profile record is
     0x33 bytes, and the mode byte is at record+0x34 (bit 7 = custom colours).
   - The tick calls the current effect through the 9-entry effect table at 0x7B1C (internal
     modes 0–8).
   - Mode changes go through `FUN_000068d4`, which uses the per-mode init table at 0x7AF8.
2. **Effects** write RGB into the key framebuffer at 0x20000BA4: 88 keys × 3 bytes, in key index
   order. The side LEDs follow at +0x108.
   - Rainbow (internal mode 2) paints column by column through the layout matrix at 0x7838.
3. **Overlays:** the frame is copied to 0x2000131F, then the static layer, Caps/Num/Scroll lock
   and Fn indicators are applied (`FUN_00005604`, `FUN_00005884`).
   - The static layer is enabled per profile by a bit at state+0x9B. It stores one 4-bit
     palette index per key at state+0x9C (values below 7 pick from the RAM palette at
     0x20000034).
4. **Output buffers:** keys go to 0x20000D24 (`FUN_000030c0`, 0x58 keys). Side LEDs go to
   0x20000CAC (`FUN_00003098`, 0x28 LEDs). The combined buffer is 128 LEDs × 3 bytes.
5. **LED scan:**
   - The Timer0 interrupt calls the callback at 0x31C0. It scans 8 rows; for each row,
     `FUN_00001c28` gathers 16 LEDs × 4 channels through the pointer tables at 0x200001F4 and
     0x200003F4.
   - `FUN_00006f38` then shifts 64 16-bit words to a chain of LED drivers bit-banged on GPIO
     (0x500042C0: clock at +0x24, data at +0x28, latch at −0x4C), in `FUN_00004874`. A latch
     length of 1 means data latch; 7 means global latch.
6. **Brightness** is applied only in `FUN_00006f38`: each channel value =
   `brightness_mult × colour_byte`.
   - The RGB multiplier is at 0x2000017D and the 4th channel's is at 0x2000017E.
   - Both are set to `(level & 0xF) << 4`, i.e. 0–240, in the code near the callers of
     `FUN_0000316c` / `FUN_00003160`.
   - Brightness is one global value. There is no per-key brightness anywhere in stock firmware.

## Writing a patch

A small change to an effect needs no free space inside the image and no relocation. The approach
below has been used on a PRO 88 to make Rainbow fade towards the top row.

1. **Place new code after the stock image.** `firmware_info.py` reports the free space. APROM is
   32 KB, so a PRO image has only 72–108 bytes for new code; a TE image has about 2.8 KB. Every
   image ends on a 4-byte boundary.
2. **Redirect one effect-table entry.** Point it at your code (Thumb address, low bit set). For
   Rainbow that is the word at the "Rainbow" table entry, e.g. 0x7B24 in PRO 88 S2.03. This word
   is the only part of the stock image that needs to change.
3. **In your code, call the original effect first** (`bl` to the address the entry held). Then
   change the framebuffer: one RGB triplet per key, in key index order. The effect runs once per
   frame, before the overlays and brightness, so whatever you write is still subject to lock
   indicators, the static layer and the global brightness.
4. **Use the image's real row membership** if you work per row (see "Physical rows").
5. **Keep it Thumb-1 (ARMv6-M)** and preserve r4–r11. Effects are called as ordinary functions.
6. **Flash with** `tools/isp_flash.py IMAGE --modified`. Check first without `--yes`: it lists
   the ranges that differ from the stock image, which should be just the table entry plus your
   appended code.

The patched image keeps the stock version string, so the keyboard still reports the stock
version after flashing.
