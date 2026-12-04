#!/usr/bin/env python3
"""Analyze the Bambu P1S AP board flash dump.

    analyze_flash.py map     [flash_dump.bin]           block map, NVS pages, stray bits
    analyze_flash.py spiffs  [flash_dump.bin] [-o DIR]  list SPIFFS files, extract with -o

Only the Python standard library is needed.
"""
import argparse
import collections
import math
import os
import re
import struct

SECTOR = 0x1000

# The plaintext SPIFFS partition. Offsets are confirmed by the per-block magic.
SPIFFS_BASE = 0x9E8000
SPIFFS_SIZE = 0x600000
SPIFFS_PAGE = 256
SPIFFS_BLOCK = 4096
SPIFFS_MAGIC = 0x20140529

# NVS partitions found in the dump: (offset, pages to scan).
NVS_AREAS = [(0x12000, 8), (0x7B0000, 16), (0x7C0000, 16), (0x7D0000, 24)]


def entropy(buf):
    counts = collections.Counter(buf)
    return -sum(c / len(buf) * math.log2(c / len(buf)) for c in counts.values())


def classify(sector):
    if sector == b"\xff" * len(sector):
        return "erased"
    filled = sum(b != 0xFF for b in sector)
    if filled < len(sector) // 2:
        return "partial"
    return "random" if entropy(sector) > 7.9 else "structured"


def cmd_map(data, _args):
    print("Block map (4 KB sectors):")
    start, prev = 0, None
    for off in range(0, len(data) + 1, SECTOR):
        kind = classify(data[off:off + SECTOR]) if off < len(data) else None
        if kind != prev:
            if prev is not None:
                print(f"  {start:#09x}-{off:#09x} {off - start:#9x}  {prev}")
            start, prev = off, kind

    print("\nNVS pages:")
    for base, pages in NVS_AREAS:
        for page in range(pages):
            off = base + page * SECTOR
            header = data[off:off + 32]
            if header == b"\xff" * 32:
                continue
            state, seq = struct.unpack("<II", header[:8])
            bitmap = data[off + 32:off + 64]
            slots = collections.Counter(
                (bitmap[i // 4] >> (2 * (i % 4))) & 3 for i in range(126))
            name = {0xFFFFFFFE: "active", 0xFFFFFFFC: "full"}.get(state, hex(state))
            print(f"  {off:#09x} {name:6} seq={seq} written={slots[2]} "
                  f"erased={slots[0]} empty={slots[3]}")

    print("\nIsolated non-0xFF bytes inside erased areas (likely bit errors):")
    for m in re.finditer(rb"(?<=\xff{64})[^\xff](?=\xff{64})", data):
        print(f"  {m.start():#09x} = {data[m.start()]:#04x}")


def spiffs_scan(data):
    """Return {(object id, header offset): file} for every index header found."""
    blocks = SPIFFS_SIZE // SPIFFS_BLOCK
    bad_magic = 0
    headers, pages = [], collections.defaultdict(dict)
    for bix in range(blocks):
        block = SPIFFS_BASE + bix * SPIFFS_BLOCK
        magic = struct.unpack("<H", data[block + 252:block + 254])[0]
        if magic != (SPIFFS_MAGIC ^ SPIFFS_PAGE ^ (blocks - bix)) & 0xFFFF:
            bad_magic += 1
        for pix in range(1, SPIFFS_BLOCK // SPIFFS_PAGE):
            off = block + pix * SPIFFS_PAGE
            obj, span, flags = struct.unpack("<HHB", data[off:off + 5])
            if obj in (0, 0xFFFF):
                continue
            deleted = not flags & 0x80
            if obj & 0x8000:
                if span == 0:
                    size = struct.unpack("<I", data[off + 8:off + 12])[0]
                    name = data[off + 13:off + 45].split(b"\0")[0].decode("latin1")
                    headers.append((obj & 0x7FFF, off, name, size, deleted))
            else:
                pages[obj].setdefault(span, []).append((off, deleted))
    return headers, pages, bad_magic


def spiffs_read(data, pages, obj, size):
    out = b""
    for span in sorted(pages.get(obj, {})):
        candidates = pages[obj][span]
        live = [c for c in candidates if not c[1]] or candidates
        off = live[-1][0]
        out += data[off + 5:off + SPIFFS_PAGE]
    return out if size == 0xFFFFFFFF else out[:size]


def cmd_spiffs(data, args):
    headers, pages, bad_magic = spiffs_scan(data)
    print(f"SPIFFS at {SPIFFS_BASE:#x}, {SPIFFS_SIZE // SPIFFS_BLOCK} blocks, "
          f"{bad_magic} with a bad magic")

    print("\nLive files:")
    for obj, _off, name, size, deleted in headers:
        if deleted:
            continue
        print(f"  {size:6}  {name}")
        if args.output:
            os.makedirs(args.output, exist_ok=True)
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", name.strip("/"))
            with open(os.path.join(args.output, safe), "wb") as fh:
                fh.write(spiffs_read(data, pages, obj, size))

    print("\nDeleted file headers still present (count, name):")
    gone = collections.Counter(
        re.sub(r"\d+", "N", name) if "aging_test" in name else name
        for _obj, _off, name, _size, deleted in headers if deleted)
    for name, count in gone.most_common():
        print(f"  {count:5}  {name}")

    if args.output:
        print(f"\nLive files written to {args.output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func in (("map", cmd_map), ("spiffs", cmd_spiffs)):
        p = sub.add_parser(name)
        p.add_argument("dump", nargs="?", default="flash_dump.bin")
        p.set_defaults(func=func)
        if name == "spiffs":
            p.add_argument("-o", "--output", help="directory to extract live files into")
    args = parser.parse_args()
    with open(args.dump, "rb") as fh:
        data = fh.read()
    args.func(data, args)


if __name__ == "__main__":
    main()
