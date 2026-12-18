"""Pieces shared by the HID backends."""
from __future__ import annotations


class HIDError(OSError):
    pass


def usage_pages(descriptor: bytes) -> set[int]:
    """Usage pages declared in a HID report descriptor (Usage Page global items)."""
    pages: set[int] = set()
    i = 0
    while i < len(descriptor):
        prefix = descriptor[i]
        if prefix == 0xFE:  # long item: FE, size, tag, data
            size = descriptor[i + 1] if i + 1 < len(descriptor) else 0
            i += 3 + size
            continue
        size = (0, 1, 2, 4)[prefix & 0x03]
        if prefix & 0xFC == 0x04:
            pages.add(int.from_bytes(descriptor[i + 1:i + 1 + size], "little"))
        i += 1 + size
    return pages
