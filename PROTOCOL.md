# BladeMaster vendor protocol

What swordsman sends, as worked out from DPC (DREVO Power Console) 1.1.1.9.
[`swordsman/protocol.py`](swordsman/protocol.py) notes the DPC function behind each part.

The vendor HID collection is interface 0, collection 4 (usage page 0xFF00). Everything is an
8-byte feature report with ID 5. Profiles are numbered 0–2 here and on the wire; the
command line and the keyboard call them G1–G3.

## Commands

All bytes are hex. Each command is one 8-byte report, `05 <op> <args>`, padded with zeros.

| Command | Bytes | Notes |
|---|---|---|
| Lighting | `05 FE mode b3 b4 b5 b6 b7` | see [Lighting](#lighting) |
| Profile | `05 FB p` | p = 0–2 |
| Report rate | `05 F7 n` | n = interval in ms: 1, 2, 4 or 8 (1000, 500, 250, 125 Hz) |
| Factory reset | `05 F6` | |
| Firmware | `05 F4` | reply: 0x20 bytes of ASCII, e.g. `Pro88_H0.01_S2.03` |
| Status | `05 FA` | reply: 8 bytes, see [Status](#status) |
| Key query | `05 FC p hid` | reply: 0x100 bytes (`dump-key` shows it) |
| Colour query | `05 FD p` | reply: 0x198 bytes |

**Queries.** Send the command with SetFeature, then read the reply with repeated 8-byte
GetFeature reads and join them until the full length has arrived.

**Key and colour writes** are longer payloads (below), sent as a stream of reports ([Framing](#framing)).

## Lighting

`05 FE mode b3 b4 b5 b6 b7`. Mode 0 (off) needs only the mode byte.

| Mode | Name | | Mode | Name |
|---|---|---|---|---|
| 0 | off | | 7 | reactive |
| 1 | static | | 8 | marquee |
| 2 | spectrum | | 9 | aurora |
| 3 | rainbow | | 10 | icy-fire |
| 4 | power-gauge | | 11 | fn |
| 5 | breathing | | 12 | custom (per-key colours) |
| 6 | twinkling-stars | | | |

- **b3:** bits 0–3 brightness (0–15), bits 4–6 speed (0–4, modes 2–9 only), bit 7 set for static.
- **b4–b6:** R, G, B in the modes that take a colour (static, breathing, twinkling-stars,
  reactive, aurora).
- **Rainbow:** b4 is the direction instead: 0 right, 1 left, 2 down, 3 up.
- **Icy-fire and fn:** DPC's defaults put `FF E1` in b5–b6. What they mean isn't understood,
  and swordsman only sends those defaults.

## Status

`05 FA`, reply of 8 bytes, as observed on a PRO 88:

| Byte | Meaning |
|---|---|
| 0 | active profile, 0–2 |
| 1 | lighting effect: mode − 1, so 0 = static … 8 = aurora |
| 2 | 1 while custom per-key colours are on |
| 3 | usually 3; was 2 for a while after lighting was turned off. Unknown |
| 4–7 | 4, 6 and 7 are always 0, 5 is always 1 |

## Key payload

Remaps, macros, disables and restores all use the same 0x100-byte payload, one per key and profile:

    FF 00 slot>>4 (slot<<4)&FF repeat   (hid, timing) (hid, timing) ...

- **slot** = `profile × slots + key index`. `slots` is 0x5B, 0x5C or 0x5F for the 87-, 88- or
  91-key layout. The **key index** is the key's position in DPC's per-layout key table, which is
  also its order in `swordsman keys`. The same index addresses colours.
- **Pairs** are a HID usage code and a timing byte. `timing`: bit 7 set for a release (clear for
  a press), bits 5–6 the unit (10 ms, 50 ms, 100 ms, 1 s), bits 0–4 the count. The timing is the
  delay after the event.
- **repeat:** 0 for a plain remap; otherwise how many times a macro or combo plays.
- **Remap to one key:** repeat 0, then `hid 00 hid 80` (press, release).
- **Combo** (such as `lctrl+c`): repeat 1, press every key in order, then release every key in
  order, each 10 ms apart.
- **Macro:** the events in order, up to 125 pairs. The keyboard's macro clock runs slow, about
  1.92 times, so swordsman divides delays by that.
- **Restore a key:** all zeros after the header. **Disable:** all 0xFF after the header.

## Colour payload

0x198 bytes, in effect only in custom mode (mode 12):

    F3 00 00 L  then 3 bytes (R G B) per key, by key index, then 3 bytes per side LED

- **L** is the LED count, keys plus the 40 side LEDs: 0x7F, 0x80 or 0x83 for the 87, 88 or 91
  layout. Key `i` is at byte `4 + i×3`, and the strip follows the last key.
- The strip runs clockwise seen from above: back, right side, front (right to left), left side.
  Where LED 0 sits on the back edge isn't pinned down.
- There is no profile field. The query takes one, but swordsman only writes colours to the
  active profile (`apply` switches profile first).
- Custom mode has to be selected first: swordsman sends `05 FE 0C ...`, waits 30 ms, then sends
  the payload.

## Framing

Payloads go out as a stream of 8-byte reports. The first is `05` plus the first 7 payload bytes.
Every later one is `05 00` plus the next 6 bytes. A payload of length N takes N÷6 reports.

DPC sends 7 payload bytes per report, with no `00`, to firmware whose version contains `180905`.
swordsman supports it, but no known firmware matches.
