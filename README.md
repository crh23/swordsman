# swordsman

A small, dependency-free replacement for the settings side of **DREVO Power Console**
(DPC 1.1.1.9) for DREVO BladeMaster keyboards. It was built by reverse engineering
DPC's native modules (`Drevo.DriverComm.dll`, `Drevo.MainDlg.dll`, `Drevo.StartupMgrDlg.dll`,
`Drevo.Config.dll`) and has been checked against a BladeMaster PRO 88 (firmware
`Pro88_H0.01_S2.03`). On that keyboard, reading settings and the lighting command have been
confirmed by eye, and key remapping has been confirmed by reading the stored entry back.

> **Not affiliated with DREVO.** This is an independent project, not made or endorsed by DREVO
> or its owners. "DREVO" and "BladeMaster" are their trademarks and are used here only to say
> which keyboards this works with. No DREVO software or firmware is included in this repository.
> You use this at your own risk (see [LICENSE](LICENSE)).

Requirements: Windows, Python 3.11 or later. It uses only the standard library and talks to the
keyboard through `hid.dll` and `setupapi.dll`. Close DPC before using it.

```powershell
python -m swordsman info
```

Or install it, which adds a `swordsman` command:

```powershell
pip install -e .
```

## Supported keyboards

| Model | PID | Layout |
|---|---|---|
| BladeMaster PRO 87 | 0xB57E | 87 |
| BladeMaster PRO 88 (ISO) | 0xB58E | 88 |
| BladeMaster PRO 91 | 0xB5BE | 91 |
| BladeMaster TE 87 / 88 / 91 | 0xB51F / 0xB58F / 0xB5BF | 87 / 88 / 91 |

All of these use vendor ID 0x1A2C. Only the PRO 88 has been tested on hardware.

## Commands

Profiles are numbered 1–3, matching the G1–G3 keys. Commands that take `-p` default to profile 1.

| Command | What it does |
|---|---|
| `list` | lists connected keyboards |
| `info` | shows model, firmware, bulk framing and raw status bytes |
| `profile N` | switches the active on-board profile |
| `light MODE [-b 0-15] [-s 0-4] [-c RRGGBB] [-d right\|left\|down\|up]` | sets the lighting effect on the active profile |
| `colors [--all RRGGBB] [--key w,a,s,d=ff0000 ...] [-b N]` | sets per-key colours and switches to Custom mode |
| `rate 125\|250\|500\|1000` | sets the USB polling rate |
| `remap KEY TARGET [-p N]` | sends TARGET when KEY is pressed. A combo such as `lwin+l` presses its keys in order and releases them in order |
| `macro KEY "down:lctrl,tap:c,up:lctrl,wait:100" [-r REPEAT] [-p N]` | records a macro of down, up, tap and wait (ms) steps |
| `disable KEY... [-p N]` | makes keys do nothing |
| `default KEY... \| --all [-p N]` | restores keys to their own function |
| `keys` | lists the key names you can use |
| `apply FILE.toml` | applies a whole configuration (see [example.toml](example.toml)) |
| `dump-key KEY [-p N]` | debug: hex dump of the key's stored entry |
| `reset --yes` | factory reset. **Erases all on-board remaps, macros and colours** |

The lighting modes are off, static, spectrum, rainbow, power-gauge, breathing, twinkling-stars,
reactive, marquee, aurora, icy-fire, fn and custom. Only static, breathing, twinkling-stars,
reactive and aurora take a colour. Only rainbow takes a direction.

Examples:

```powershell
python -m swordsman light breathing -c 00aaff -s 2 -b 12
```

```powershell
python -m swordsman remap capslock lctrl
```

```powershell
python -m swordsman colors --all 202020 --key "w,a,s,d=ff0000" --key "esc=00ffff"
```

```powershell
python -m swordsman apply example.toml
```

## Protocol notes

The keyboard exposes a vendor HID collection on interface 0, collection 4 (usage page 0xFF00).
All traffic uses 8-byte feature reports with report ID 5.

| Command | Bytes | Notes |
|---|---|---|
| Lighting | `05 FE mode b3 r g b 00` | b3 bits 0–3 = brightness, bits 4–6 = speed; Static sets bit 7. For rainbow, `r` is the direction |
| Profile | `05 FB p` | p = 0–2 |
| Report rate | `05 F7 n` | n = 1/2/4/8 → 1000/500/250/125 Hz |
| Factory reset | `05 F6` | |
| Firmware | `05 F4` | then 4 GetFeature reads of ASCII |
| Status | `05 FA` | 8 bytes, meaning unknown |
| Key query | `05 FC p hid` | 0x100 bytes, returned as 8-byte reads |
| Colour query | `05 FD p` | 0x198 bytes |

Key and colour writes are bulk payloads sent as a stream of reports:

- **Key payload** (0x100 bytes): `FF 00 slot>>4 (slot<<4)&FF`, then `repeat`, then
  `(hid, timing)` pairs.
  - `slot` = profile × slots per profile (0x5B, 0x5C or 0x5F for the 87, 88 or 91 layouts) +
    the key's index.
  - In `timing`, bit 7 means release, bits 5–6 are the unit (10 ms, 50 ms, 100 ms or 1 s) and
    bits 0–4 are the count.
  - All zeros means default and all 0xFF means disabled.
- **Colour payload** (0x198 bytes): `F3 00 00 L`, then RGB triplets at `4 + index×3`.
  `L` is 0x7F, 0x80 or 0x83 for the 87, 88 or 91 layouts.
- **Framing:** firmware whose version string contains `180905` takes 7 data bytes per report.
  Older firmware, including `S2.03`, takes the first report as `05 d0..d6` and every later one as
  `05 00 d(n)..d(n+5)`.

## Known gaps and uncertainties

- **Mouse and media keys.** DPC can assign mouse buttons and media keys (DPC internal codes
  F1–F4, E8–EA, F8–FA). The exact semantics are unconfirmed, so this is not implemented.
- **Per-key effect layer.** DPC's per-key effect layer (the `F2` payload) is not implemented.
  Custom mode with `colors` covers static per-key colours.
- **Macro timing unit 2.** The 100 ms unit is inferred, not observed. `macro` waits use the
  10 ms, 50 ms and 1 s units where possible.
- **Off mode.** `light off` sends mode 0 as DPC does. Whether the firmware keeps the previous
  effect's settings is untested.
- **Unconfirmed decoding.** The meaning of the status (`FA`) bytes and of the side-LED region
  of the colour payload is not confirmed.
- **Default readback.** After `default`, `dump-key` shows zeros where an untouched key shows
  0xFF. DPC writes the same zero payload for "Default".

## Firmware

[firmware/](firmware/README.md) is for people who want to study or modify the keyboards' own
firmware. It covers the PRO 87/88/91, TE 87/88/91 and TS 87:

- where to download DREVO's updaters, and a tool that extracts and verifies the stock images;
- a tool that finds the main structures in any of those images;
- notes on the MCU, the bootloader and the lighting code, and how to add code to an image;
- a probe and a flasher for the keyboard's Nuvoton bootloader.

No firmware is included. Start with [firmware/README.md](firmware/README.md).

## Tests

```powershell
python -m unittest discover -s tests
```

The tests check packet builders against byte sequences taken from DPC's code, and run `apply`
against a fake keyboard. They do not touch the hardware, and they do not need any DREVO files.
If you have extracted the stock firmware images into `firmware/`, the firmware tests also check
the analysis of each one against [firmware/NOTES.md](firmware/NOTES.md). Without them, that test
is skipped.

## Licence

[MIT](LICENSE). This covers the code and notes in this repository only, not DREVO's software
or firmware.
