# swordsman

A small, dependency-free replacement for the settings side of **DREVO Power Console** (DPC
1.1.1.9) for DREVO BladeMaster keyboards, reconstructed from DPC's code. Tested on a PRO 88
(firmware `Pro88_H0.01_S2.03`).

> **Not affiliated with DREVO.** "DREVO" and "BladeMaster" are their trademarks, used only to say
> which keyboards this works with. No DREVO software or firmware is included. Use at your own risk
> (see [LICENSE](LICENSE)).

Requires Windows and Python 3.11+. Close DPC first.

```powershell
python -m swordsman info
```

`pip install -e .` adds a `swordsman` command to your shell.

## Keyboards

| Model | PID | Layout |
|---|---|---|
| BladeMaster PRO 87 / TE 87 / TS 87 | 0xB57E / 0xB51F / 0xB51F | 87 (ANSI) |
| BladeMaster PRO 88 / TE 88 | 0xB58E / 0xB58F | 88 (ISO) |
| BladeMaster PRO 91 / TE 91 | 0xB5BE / 0xB5BF | 91 (JIS) |

All use vendor ID 0x1A2C. The TS 87 shares the TE 87's PID and shows as a TE 87. Only the PRO 88
has been tested.

## Commands

Profiles are 1–3, called G1–G3 and switched on the keyboard with Fn+F1–F3; `-p` defaults to 1.

| Command | What it does |
|---|---|
| `list` | lists connected keyboards |
| `info` | model, firmware version and raw status |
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
| `dump-key KEY [-p N]` | hex dump of the entry the keyboard stores for a key (for debugging; layout in [PROTOCOL.md](PROTOCOL.md#key-payload)) |
| `reset --yes` | factory reset: **erases all remaps, macros and colours** |

Modes: off, static, spectrum, rainbow, power-gauge, breathing, twinkling-stars, reactive, marquee,
aurora, icy-fire, fn, custom. `custom` shows the colours set by `colors`. Static, breathing, twinkling-stars, reactive and aurora take a
colour; rainbow takes a direction. Besides the names `keys` lists, remap and macro targets can be
`kp-0`…`kp-9`, `kp-plus` and the other keypad keys, `numlock`, or `f13`…`f20`.

The knob (87 and 88 layouts only) is four keys: `knob-click`, `knob-double`, `knob-ccw` and `knob-cw`.
They can be remapped like any other key, but not to volume, since media keys aren't supported
yet. The knob keys are untested, even on the PRO 88.

```powershell
python -m swordsman light breathing -c 00aaff -s 2 -b 12
```

```powershell
python -m swordsman remap capslock lctrl
```

## Known gaps

- Mouse-button and media-key targets (volume and so on) are not implemented, and neither is
  DPC's per-key effect layer (a separate per-key lighting layer in DPC, with its own payload).
- Delays in `macro` are rounded to the keyboard's own timing steps (about 20 ms up to 0.6 s, then
  coarser). That was measured on a PRO 88 only; other models may differ.
- The side strip takes one colour; the payload allows one per LED. Of the status reply, only the
  profile, mode and custom-colour bytes are understood.
- Untested: what the keyboard's own Fn lighting shortcuts do after `light off`. Turning lighting
  back on with `light` works normally.

## Protocol

[PROTOCOL.md](PROTOCOL.md) has the commands and payload formats swordsman sends.

## Firmware

[firmware/](firmware/README.md) covers getting, analysing and flashing the keyboards' own
firmware.

## Help wanted

Only the PRO 88 has been tested. If you have another model, the output of
`python -m swordsman info` and [`tools/isp_probe.py`](tools/isp_probe.py), or a note that the
keyboard isn't found, would help.

## Tests

```powershell
python -m unittest discover -s tests
```

They need no hardware and no DREVO files. Firmware images extracted into `firmware/` are also
checked against [firmware/NOTES.md](firmware/NOTES.md).

## Licence

[MIT](LICENSE), for this repository's code and notes only.
