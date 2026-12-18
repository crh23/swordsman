# swordsman

> [!WARNING]
> **EXPERIMENTAL BRANCH: Linux and macOS support is untested.** This branch adds Linux and macOS
> support, including firmware flashing, written without access to either system with a keyboard
> attached. It may not find the keyboard, or may fail when it does. Windows works as on `main`.
> If you try it on Linux or macOS, please report what happens.

Change the settings on a DREVO BladeMaster keyboard without **DREVO Power Console** (DPC):
lighting, per-key colours, key remaps, macros and polling rate. Small, and no dependencies.

> **Not affiliated with DREVO.** "DREVO" and "BladeMaster" are their trademarks, used only to say
> which keyboards this works with. No DREVO software or firmware is included. Use at your own risk
> (see [LICENSE](LICENSE)).

## Keyboards

- BladeMaster PRO 87, TE 87 and TS 87
- BladeMaster PRO 88 and TE 88
- BladeMaster PRO 91 and TE 91

Only the PRO 88 has been tested. If you have another one, see [Help wanted](#help-wanted).

## Getting started

Needs Python 3.11+ on Windows, Linux or macOS. Linux and macOS are untested. On Windows, close
DPC first.

- **Linux:** the keyboard's HID node is root-only by default. To use swordsman without `sudo`,
  save this as `/etc/udev/rules.d/70-drevo-blademaster.rules`, then unplug and replug the
  keyboard. The second line is for the firmware flasher's bootloader:

  ```
  SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1a2c", ATTRS{idProduct}=="b57e|b58e|b5be|b51f|b58f|b5bf", TAG+="uaccess"
  SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0416", ATTRS{idProduct}=="3f00", TAG+="uaccess"
  ```

- **macOS:** settings go through the same USB interface as typing, so macOS asks for **Input
  Monitoring** permission on first use. Allow it for your terminal app in System Settings >
  Privacy & Security, then run the command again.

Firmware flashing ([firmware/](firmware/README.md)) is tested on Windows only.

From this folder:

```powershell
python -m swordsman info
```

Or run `pip install -e .` once to get a `swordsman` command.

Some examples:

```powershell
python -m swordsman light breathing -c 00aaff -s 2 -b 12
```

```powershell
python -m swordsman colors --all 202020 --key w,a,s,d=ff0000
```

```powershell
python -m swordsman remap capslock lctrl
```

```powershell
python -m swordsman macro f12 "down:lctrl,tap:c,up:lctrl"
```

To keep a whole setup in one file, see [example.toml](example.toml) and use `apply`.

## Commands

Profiles are 1–3, called G1–G3 and switched on the keyboard with Fn+F1–F3; `-p` defaults to 1.

| Command | What it does |
|---|---|
| `list` | lists connected keyboards |
| `info` | model, firmware version, and the current profile, mode and colours |
| `profile N` | switches the active profile |
| `light MODE [-b 0-15] [-s 0-4] [-c RRGGBB] [-d right\|left\|down\|up]` | sets the lighting effect |
| `colors [--all RRGGBB] [--key KEYS=RRGGBB ...] [--side RRGGBB] [-b 0-15]` | sets per-key and side-strip colours (switches to Custom mode). `--all` is the base colour; each `--key` gives one colour to a comma-separated list of keys, e.g. `--key w,a,s,d=ff0000`, and can be repeated; `--side` defaults to the `--all` colour |
| `rate 125\|250\|500\|1000` | sets the USB polling rate |
| `remap KEY TARGET [-p N]` | makes KEY send TARGET: a key, a combo like `lwin+l`, or a HID code like `0x68` |
| `macro KEY "down:lctrl,tap:c,up:lctrl,wait:100" [-r N] [-p N]` | assigns a macro (wait in ms). `-r` is how many times it plays, default 1 |
| `disable KEY... [-p N]` | makes keys do nothing |
| `default KEY... \| --all [-p N]` | restores keys |
| `keys [--layout 87\|88\|91]` | lists key names |
| `apply FILE.toml` | applies a whole configuration ([example.toml](example.toml)) |
| `reset --yes` | factory reset: **erases all remaps, macros and colours** |
| `dump-key KEY [-p N]` | for debugging: hex dump of what the keyboard stores for a key |

Lighting modes: off, static, spectrum, rainbow, power-gauge, breathing, twinkling-stars, reactive,
marquee, aurora, icy-fire, fn, custom. `custom` shows the colours set by `colors`. Static,
breathing, twinkling-stars, reactive and aurora take a colour; rainbow takes a direction.

Besides the names `keys` lists, remap and macro targets can be `kp-0`…`kp-9`, `kp-plus` and the
other keypad keys, `numlock`, or `f13`…`f20`.

The knob (87 and 88 only) normally controls the lighting. Its four actions can be remapped like
keys: `knob-click`, `knob-double`, `knob-ccw` and `knob-cw`. Not to volume yet, since media keys
aren't supported. This is untested, even on the PRO 88.

## Known gaps

- No mouse-button or media-key (volume and so on) targets.
- No per-key effects (DPC's separate per-key lighting layer).
- The side strip takes one colour.
- Macro delays are rounded to the keyboard's own timing steps: about 20 ms up to 0.6 s, then
  coarser. Measured on a PRO 88 only.

## Help wanted

If you have a model other than the PRO 88, the output of `python -m swordsman info` and
[`tools/isp_probe.py`](tools/isp_probe.py) would help. So would a note that the keyboard isn't
found.

## Technical details

swordsman reimplements the settings side of DPC 1.1.1.9, reconstructed from DPC's code. It was
tested on a PRO 88 running firmware `Pro88_H0.01_S2.03`.

### USB IDs

All use vendor ID 0x1A2C.

| Model | PID | Layout |
|---|---|---|
| BladeMaster PRO 87 / TE 87 / TS 87 | 0xB57E / 0xB51F / 0xB51F | 87 (ANSI) |
| BladeMaster PRO 88 / TE 88 | 0xB58E / 0xB58F | 88 (ISO) |
| BladeMaster PRO 91 / TE 91 | 0xB5BE / 0xB5BF | 91 (JIS) |

The TS 87 shares the TE 87's PID, so it shows up as a TE 87.

### Protocol

[PROTOCOL.md](PROTOCOL.md) has the commands and payload formats swordsman sends, including the
key entry `dump-key` prints ([key payload](PROTOCOL.md#key-payload)). The side-strip payload
allows one colour per LED, though swordsman sends one for all. Of the status reply `info` reads,
only the profile, mode and custom-colour bytes are understood.

### Firmware

[firmware/](firmware/README.md) covers getting, analysing and flashing the keyboards' own
firmware.

### Tests

```powershell
python -m unittest discover -s tests
```

They need no hardware and no DREVO files. Firmware images extracted into `firmware/` are also
checked against [firmware/NOTES.md](firmware/NOTES.md).

## Credits

Reverse engineered with the help of [REA](https://rea.tools/).

## Licence

[MIT](LICENSE), for this repository's code and notes only.
