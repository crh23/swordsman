# BladeMaster PRO / TE firmware notes

Mostly from reading `Pro88_H0.01_S2.03` in Ghidra, plus comparing all nine stock images
([README.md](README.md)) byte by byte, which `swordsman/firmware.py` automates.
Addresses are flash offsets, except those starting with `0x2000`, which are RAM, and `0x5000…`,
which are peripheral registers. Function names like `FUN_00005c84` are Ghidra's automatic names
(the function's address); the Ghidra project isn't in this repository, so go by the address.

## Hardware

- **MCU: Nuvoton NUC121SC2AE** (Cortex-M0, 32 KB APROM, 4.5 KB LDROM, 8 KB SRAM, no data flash).
  The PRO 88's bootloader reports device ID 0x00012105. Every image, PRO and TE, uses the same
  register-unlock sequence and peripheral addresses, so the TE boards very probably use the same
  chip, but none has been probed.
- **Bootloader: Nuvoton's ISP-over-HID loader in LDROM** (version 0x31, HID 0416:3F00 on every
  plug-in; read from a PRO 88).
  - CONFIG0 = 0xF78FFF7F: boots from LDROM, flash not locked. CONFIG1 = 0x00007C00.
  - DREVO's updater (`DrevoFirmware.exe`, the same program for PRO and TE) uses Nuvoton's
    `ISPLdCMD`, Nuvoton's ISP command-line tool.
  - The application never touches the flash controller, so an APROM update cannot overwrite the
    bootloader.
- **USB:** VID 0x1A2C. The TE 87 and TS 87 share PID 0xB51F; only their version strings
  (`TE87_H0.11_…`, `TE87_H1.00_…`) tell them apart.
- **Settings** live on a 2 MB SPI flash chip, one pair of 4 KB sectors per profile (the reason for a pair isn't known): 0x1FD000 /
  0x1FC000, 0x1FB000 / 0x1FA000, 0x1F9000 / 0x1F8000. This is the same in every image.

## Two firmware families

All images share one design: the same mode tables, Rainbow code and framebuffer use. They come
from two code bases:

| | PRO (H0.01) | TE / TS (H0.11, H1.00) |
|---|---|---|
| Free space | 72–284 bytes | 2.8–3.2 KB |
| Startup | reset 0xD5, plain RW data | reset 0x181, Keil `__scatterload` with `__decompress1`-compressed RW data |
| Profile record | 0x33 bytes | 0x43 bytes (H1.00: 0x45) |
| Row data | 6 × 18 matrix of key indices in flash | first and last key index per row, in RAM |

Columns: *Effect table* is the list of 9 effect function pointers, *Rainbow* is effect 2's
address, *Worker* is the function it wraps, and the last three are found as described below.

| Version | PID | Size | Effect table | Rainbow | Worker | Framebuffer | Profile state | Keys per row |
|---|---|---|---|---|---|---|---|---|
| Pro87_H0.01_S2.03 | B57E | 0x7FB8 | 0x7B20 | 0x6700 | 0x670C | 0x20000BA4 | 0x20001624 | 16/17/17/13/13/11 |
| Pro88_H0.01_S2.03 | B58E | 0x7FB8 | 0x7B1C | 0x66FC | 0x6708 | 0x20000BA4 | 0x20001628 | 16/17/17/13/14/11 |
| Pro91_H0.01_S2.03 | B5BE | 0x7F94 | 0x7AF0 | 0x66E8 | 0x66F4 | 0x20000BA4 | 0x20001648 | 16/17/17/14/14/13 (matrix) |
| Pro91_H0.01_S1.66 | B5BE | 0x7EE4 | 0x7A40 | 0x6694 | 0x66A0 | 0x20000BA4 | 0x20001648 | 16/17/17/14/14/13 (matrix) |
| TE87_H0.11_S1.15 | B51F | 0x74EC | 0x6D24 | 0x5B40 | 0x5B4C | 0x20000BA8 | 0x200019A0 | 16/17/17/13/13/11 |
| TE88_H0.11_S1.15 | B58F | 0x74DC | 0x6D08 | 0x5B24 | 0x5B30 | 0x20000BA8 | 0x200019A4 | 16/17/17/13/14/11 |
| TE91_H0.11_S1.15 | B5BF | 0x74C0 | 0x6CD8 | 0x5B30 | 0x5B3C | 0x20000BA8 | 0x200019C4 | 16/18/17/13/14/13 |
| TE87_H0.11_S1.12 | B51F | 0x749C | 0x6CD4 | 0x5A68 | 0x5A74 | 0x20000B23 (odd but real: referenced as often as the other images' framebuffers; RAM byte arrays here need no alignment) | 0x20001918 | 16/17/17/13/13/11 |
| TE87_H1.00_S1.02 | B51F | 0x7334 | 0x6BC8 | 0x5A10 | 0x5A1C | 0x20000B58 | 0x20001950 | 16/17/17/13/13/11 |

Keys per row come from the layout matrix on PRO and from the row table on TE, so the PRO 91 counts
reflect the matrix's misplaced key (see [Rows](#rows)); the TE 91 counts are the physical rows.
The PRO 87 and 88 counts equal the TE ones.

How `swordsman/firmware.py` finds these:

- **Mode tables:** the first run of 18 Thumb pointers into the image, 9 mode-init functions
  followed by 9 effect functions. Effect *n* is swordsman mode *n* + 1: static, spectrum,
  rainbow, power-gauge, breathing, twinkling-stars, reactive, marquee, aurora. Off, icy-fire, fn and
  custom have no entry in these tables. The table index for rainbow is 2, so its entry is the effect
  table + 8 (the "Rainbow entry" `firmware_info.py` prints).
- **Rainbow:** effect 2. It is always a wrapper `push {r4,lr}; movs r0,#1; bl worker; pop {r4,pc}`.
- **The worker:** its first two PC-relative literals are the profile state and the framebuffer.
  Its first `movs r2,#n` is the profile record size.
- **PRO rows:** the worker also loads the layout matrix. It compares key indices with the key
  count (`cmp r0,#N`), which is also the matrix's padding.
- **TE rows:** the worker calls an accessor `ldr r1,=table; lsls r0,r0,#1; adds r0,r0,r1; bx lr`.
  `table` is in RAM; its initial contents are rebuilt by decompressing the image's RW data, as
  the startup code does.

## Rows

The PRO layout matrix doesn't always agree with the physical layout:

- **PRO 88:** the matrix puts key 62 (ISO #) in row 2 and key 46 (Enter) in row 3, as on ANSI.
- **PRO 91:** the matrix puts key 29 (Yen, beside Backspace) in row 3.

DPC's key tables and the TE firmware put these keys in the expected rows, so every row is a
contiguous range of key indices there. Check with `firmware_info.py --rows` before relying on
rows.

## Lighting pipeline (PRO 88 S2.03 only)

1. **Frame tick** `FUN_00005c84`. The profile state is at 0x20001628: current profile at +1,
   0x33-byte records, mode byte at +0x34 (bit 7 = custom colours). That offset is past the 0x33-byte record size, so
   it is probably measured from the start of the state block, not the record; not checked. It calls the effect for
   the current internal mode (0–8) through the effect table at 0x7B1C. Mode changes go through
   `FUN_000068d4` and the init table at 0x7AF8.
2. **Effects** write RGB to the framebuffer at 0x20000BA4: 88 keys × 3 bytes in key index order,
   then the side LEDs at +0x108. Rainbow paints column by column through the layout matrix at
   0x7838.
3. **Overlays:** the frame is copied to 0x2000131F. Then the static layer and the lock and Fn
   indicators are applied (`FUN_00005604`, `FUN_00005884`). The static layer has an enable bit at
   state+0x9B and a 4-bit palette index per key at state+0x9C. The palette is in RAM at 0x20000034.
4. **Output:** the side LEDs go to 0x20000CAC (`FUN_00003098`) and the keys to 0x20000D24
   (`FUN_000030c0`), so one 128-LED × 3-byte buffer (40 side LEDs, then 88 keys).
5. **LED scan:** the Timer0 callback at 0x31C0 scans 8 rows. `FUN_00001c28` gathers each row's 16
   LEDs × 4 channels (red, green, blue and a fourth whose use isn't known). `FUN_00006f38` then shifts 64 words to a chain of LED drivers bit-banged on
   GPIO 0x500042C0 (clock +0x24, data +0x28, latch −0x4C) in `FUN_00004874`.
6. **Brightness** is applied only in `FUN_00006f38`: channel = multiplier × colour byte. The
   multipliers are at 0x2000017D (RGB) and 0x2000017E (the fourth channel), each set to
   `(level & 0xF) << 4`. Brightness is global; stock firmware has no per-key brightness.

## Writing a patch

This approach has been used on a PRO 88 to change Rainbow.

1. **Append code after the image.** Images end on a 4-byte boundary and APROM is 32 KB, so the
   free space is what `firmware_info.py` reports: little on PRO, about 3 KB on TE.
2. **Redirect one effect-table entry** to your code (Thumb address, low bit set). For Rainbow that
   is `firmware_info.py`'s "Rainbow entry", for example 0x7B24 on PRO 88 S2.03. Nothing else in
   the stock image needs to change.
3. **Call the original effect first** (`bl` to the address the entry held), then edit the
   framebuffer. This runs before the overlays and brightness, which still apply.
4. **Thumb-1 only** (ARMv6-M). Preserve r4–r11; effects are ordinary functions.
5. **Flash** with `tools/isp_flash.py IMAGE --modified`. Without `--yes` it just shows the diff
   from stock, which should be only the table entry and your code.

A patched image keeps the stock version string.
