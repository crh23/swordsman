"""Static analysis of BladeMaster PRO/TE application firmware images (raw NUC121 APROM images).

`analyse(image)` finds, without any per-model hardcoded addresses:

  - the version string (e.g. `Pro88_H0.01_S2.03`), USB VID/PID and product string;
  - the lighting mode tables: 9 mode-init pointers followed by 9 effect pointers;
  - the Rainbow effect (internal mode 2) and the routine that draws it;
  - the key framebuffer, the profile-state block and its record size;
  - the rows of keys in the firmware's own layout data: the PRO family's layout matrix in flash
    or the TE family's row table in RAM (recovered by redoing the image's Keil RW-data
    decompression in Python);
  - the external SPI-flash sectors used for each profile's settings.

See firmware/NOTES.md for what these structures are.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

APROM_SIZE = 0x8000                       # NUC121SC2AE: 32 KB application flash
SRAM = (0x20000000, 0x20002000)           # 8 KB
VENDOR_ID = 0x1A2C
EFFECT_COUNT = 9
RAINBOW = 2                               # internal mode index of Rainbow (confirmed on a PRO 88)

VERSION_RE = re.compile(rb"(?P<model>(?:Pro|TE)\d{2})_(?P<hw>H\d+\.\d+)_(?P<sw>S\d+\.\d+)(?:_(?P<build>\d{12}))?")


class AnalysisError(ValueError):
    pass


def load_sums(path: Path) -> dict[str, str]:
    """sha256 -> file name, from a `sha256sum`-style file (missing file: empty)."""
    if not path.exists():
        return {}
    pairs = (line.split(maxsplit=1) for line in path.read_text().splitlines() if line.strip())
    return {digest.lower(): name.lstrip("*") for digest, name in pairs}


@dataclass(frozen=True)
class Version:
    text: str
    model: str        # "Pro88", "TE87", ...
    hw: str           # board revision, "H0.01"
    sw: str           # "S2.03"
    build: str | None  # build timestamp in TE strings, e.g. "190531154225"

    @property
    def board(self) -> str:
        """Model plus board revision: an image should only go on a keyboard reporting the same."""
        return f"{self.model}_{self.hw}"


def find_version(img: bytes) -> Version | None:
    m = VERSION_RE.search(img)
    if not m:
        return None
    return Version(m.group().decode(), m["model"].decode(), m["hw"].decode(), m["sw"].decode(),
                   m["build"].decode() if m["build"] else None)


def parse_version_string(text: str) -> Version | None:
    return find_version(text.encode("ascii", "replace"))


def vector_problems(img: bytes) -> list[str]:
    """Basic sanity checks for an APROM image. An empty list means it looks flashable."""
    problems = []
    if len(img) < 0x100:
        return [f"image is only {len(img)} bytes"]
    if len(img) > APROM_SIZE:
        problems.append(f"image is {len(img)} bytes, larger than the 32 KB APROM")
    if len(img) % 4:
        problems.append("image length is not a multiple of 4")
    sp, reset = struct.unpack_from("<II", img, 0)
    if not SRAM[0] < sp <= SRAM[1]:
        problems.append(f"initial stack pointer 0x{sp:08X} is not in SRAM")
    if not (reset & 1 and (reset & ~1) < len(img)):
        problems.append(f"reset vector 0x{reset:08X} is not a Thumb address inside the image")
    return problems


# --- tiny Thumb-1 decoder: only what the analysis needs ----------------------------------------
def _hw(img: bytes, a: int) -> int:
    return struct.unpack_from("<H", img, a)[0]


def _word(img: bytes, a: int) -> int:
    return struct.unpack_from("<I", img, a)[0]


def _ldr_literal(img: bytes, a: int) -> tuple[int, int] | None:
    """`ldr rd, [pc, #imm]` at a -> (rd, loaded word)."""
    h = _hw(img, a)
    if h >> 11 != 0b01001:
        return None
    lit = ((a + 4) & ~3) + (h & 0xFF) * 4
    return ((h >> 8) & 7, _word(img, lit)) if lit + 4 <= len(img) else None


def _bl_target(img: bytes, a: int) -> int | None:
    h1, h2 = _hw(img, a), _hw(img, a + 2)
    if h1 >> 11 != 0b11110 or h2 & 0xD000 != 0xD000:
        return None
    s = (h1 >> 10) & 1
    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
    i1, i2 = 1 - (j1 ^ s), 1 - (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        off -= 1 << 25
    return a + 4 + off


def _imm8(h: int, op: int, rd: int) -> int | None:
    """movs (op=0b00100) / cmp (op=0b00101) rd, #imm8."""
    return h & 0xFF if h >> 11 == op and (h >> 8) & 7 == rd else None


# --- Keil C runtime: RW data initialisation ---------------------------------------------------
def scatter_regions(img: bytes) -> list[tuple[int, int, int, int]]:
    """Keil `__scatterload` region table: (load address, RAM address, size, handler) per region.

    Found from its prologue `adr r0, table_offsets; ldm r0!, {r4, r5}`. Returns [] if the image
    does not use it (the PRO family's startup code is different).
    """
    for a in range(0, min(len(img), 0x400) - 4, 2):
        h = _hw(img, a)
        if h >> 11 == 0b10100 and (h >> 8) & 7 == 0 and _hw(img, a + 2) == 0xC830:
            base = ((a + 4) & ~3) + (h & 0xFF) * 4
            t0 = (base + _word(img, base)) & 0xFFFFFFFF
            t1 = (base + _word(img, base + 4)) & 0xFFFFFFFF
            if not (0 < t0 <= t1 <= len(img) and (t1 - t0) % 16 == 0):
                return []
            regions = []
            for e in range(t0, t1, 16):
                src, dst, size, fn = struct.unpack_from("<IIII", img, e)
                handler = ((t0 - 1 - fn) & 0xFFFFFFFF) if fn & 1 else fn   # odd = relative
                regions.append((src, dst, size, handler & ~1))
            return regions
    return []


def decompress1(img: bytes, src: int, size: int) -> bytes:
    """Keil's `__decompress1` (literal runs, zero runs and back-references), as used for RW data."""
    out = bytearray()
    while len(out) < size:
        token = img[src]
        src += 1
        lit = token & 7
        if not lit:
            lit, src = img[src], src + 1
        run = token >> 4
        if not run:
            run, src = img[src], src + 1
        out += img[src:src + lit - 1]
        src += lit - 1
        if token & 8:
            back, src = img[src], src + 1
            for _ in range(run + 2):
                out.append(out[-back])
        else:
            out += bytes(run)
    return bytes(out[:size])


# --- analysis --------------------------------------------------------------------------------
@dataclass
class Analysis:
    version: Version | None
    size: int
    vendor_id: int | None
    product_id: int | None
    product: str | None
    family: str                              # "PRO" (layout matrix in flash) or "TE" (row table in RAM)
    init_table: int                          # 9 mode-init function pointers
    effect_table: int                        # 9 effect function pointers, right after init_table
    init_fns: list[int]
    effect_fns: list[int]
    rainbow_worker: int                      # effect_fns[RAINBOW] is a wrapper that calls this
    framebuffer: int                         # key RGB triplets, key index order
    profile_state: int
    profile_record_size: int
    key_count: int
    rows: list[list[int]]                    # rows of the firmware's layout data, top first
    row_source: str
    spi_profile_sectors: int | None          # flash address of the profile-1 sector pair
    notes: list[str] = field(default_factory=list)

    @property
    def free_bytes(self) -> int:
        return APROM_SIZE - self.size

    @property
    def rainbow_entry(self) -> int:
        """Flash address of the effect-table word that points at Rainbow."""
        return self.effect_table + 4 * RAINBOW


def _find_mode_tables(img: bytes) -> int:
    n = len(img)
    for i in range(0x100, n - 8 * EFFECT_COUNT, 4):
        words = struct.unpack_from(f"<{2 * EFFECT_COUNT}I", img, i)
        if all(w & 1 and 0x100 < w < n for w in words):
            return i
    raise AnalysisError("no table of 9 mode-init + 9 effect pointers found")


def _usb_ids(img: bytes) -> tuple[int | None, int | None]:
    for m in re.finditer(rb"\x12\x01[\x00\x10]\x02", img):
        vid, pid = struct.unpack_from("<HH", img, m.start() + 8)
        if vid == VENDOR_ID:
            return vid, pid
    return None, None


def _product(img: bytes) -> str | None:
    m = re.search(rb"B\x00l\x00a\x00d\x00e\x00M\x00a\x00s\x00t\x00e\x00r\x00(?:[\x20-\x7e]\x00)+", img)
    return m.group().decode("utf-16-le") if m else None


def analyse(img: bytes) -> Analysis:
    notes: list[str] = []
    tables = _find_mode_tables(img)
    init_fns = [w & ~1 for w in struct.unpack_from("<9I", img, tables)]
    effect_fns = [w & ~1 for w in struct.unpack_from("<9I", img, tables + 36)]

    # Rainbow: `push {r4,lr}; movs r0,#1; bl worker; pop {r4,pc}`
    wrapper = effect_fns[RAINBOW]
    if _hw(img, wrapper) != 0xB510 or _hw(img, wrapper + 2) != 0x2001 or _hw(img, wrapper + 8) != 0xBD10:
        raise AnalysisError(f"Rainbow entry 0x{wrapper:X} is not the expected wrapper")
    worker = _bl_target(img, wrapper + 4)
    if worker is None:
        raise AnalysisError("Rainbow wrapper has no bl")

    # The worker's opening: ldr r0,=profile_state; movs r2,#record_size; ...; ldr rX,=framebuffer
    literals, record, cmps = [], None, []
    a = worker
    while a < worker + 0x60:
        if _bl_target(img, a) is not None:
            a += 4
            continue
        h = _hw(img, a)
        lit = _ldr_literal(img, a)
        if lit:
            literals.append(lit[1])
        if record is None and _imm8(h, 0b00100, 2) is not None:
            record = _imm8(h, 0b00100, 2)
        if _imm8(h, 0b00101, 0) is not None:
            cmps.append(_imm8(h, 0b00101, 0))
        a += 2
    if len(literals) < 2 or record is None:
        raise AnalysisError("Rainbow worker does not have the expected shape")
    state, fb = literals[0], literals[1]
    if not (SRAM[0] <= state < SRAM[1] and SRAM[0] <= fb < SRAM[1]):
        raise AnalysisError(f"unexpected state/framebuffer literals 0x{state:X}/0x{fb:X}")

    flash_matrix = [v for v in literals if v < len(img)]
    if flash_matrix:
        # PRO: 6 rows x 18 columns of key indices; padding = key count (the worker's cmp r0,#N)
        family, matrix = "PRO", flash_matrix[0]
        nkeys = next((c for c in cmps if 80 <= c <= 120), None)
        if nkeys is None:
            raise AnalysisError("PRO layout matrix found but no key count")
        rows = [[k for k in img[matrix + 18 * r: matrix + 18 * r + 18] if k < nkeys] for r in range(6)]
        row_source = f"layout matrix in flash at 0x{matrix:X} (6 x 18, padding {nkeys})"
    else:
        # TE: ram[base + 2r], ram[base + 2r + 1] = first and last key of row r. The accessor is
        # `ldr r1,=base; lsls r0,r0,#1; adds r0,r0,r1; bx lr`.
        family = "TE"
        base = None
        for b in range(0x100, len(img) - 8, 2):
            if _hw(img, b) >> 8 == 0x49 and struct.unpack_from("<HHH", img, b + 2) == (0x0040, 0x1840, 0x4770):
                base = _ldr_literal(img, b)[1]
                break
        if base is None:
            raise AnalysisError("no layout matrix and no TE row-table accessor")
        region = next(((s, d, z) for s, d, z, _ in scatter_regions(img) if d <= base < d + z), None)
        if region is None:
            raise AnalysisError(f"row table 0x{base:X} is not in an initialised RAM region")
        s, d, z = region
        ram = decompress1(img, s, z)
        pairs = [(ram[base - d + 2 * r], ram[base - d + 2 * r + 1]) for r in range(6)]
        rows = [list(range(first, last + 1)) for first, last in pairs]
        nkeys = pairs[-1][1] + 1
        row_source = f"row table in RAM at 0x{base:X} (first/last key per row; initial value from compressed RW data at 0x{s:X})"

    every = sorted(k for row in rows for k in row)
    if every != list(range(nkeys)):
        raise AnalysisError("rows do not cover keys 0..N-1 exactly once")
    for r, row in enumerate(rows):
        if sorted(row) != list(range(min(row), max(row) + 1)):
            notes.append(f"row {r} is not a contiguous range of key indices")

    spi = next((i for i in range(0, len(img) - 3, 4) if _word(img, i) == 0x1FD000), None)
    vid, pid = _usb_ids(img)
    return Analysis(find_version(img), len(img), vid, pid, _product(img), family, tables, tables + 36,
                    init_fns, effect_fns, worker, fb, state, record, nkeys, rows, row_source, spi, notes)
