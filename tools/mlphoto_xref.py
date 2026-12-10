#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""mlphoto_xref.py - static ADRP/ADD xref finder over the S9 firmware images.

For each target VA (a string / rodata address found by mlphoto_scan.py) it locates
the code that materialises that address, which is how we get from "the string
exists" to "this is the function that decides it".

P06/P09 are the executable image, so only those are scanned.

Usage:
  python -X utf8 tools\mlphoto_xref.py 0x11E3D21B0 0x11E3D2178 --ctx 12
  python -X utf8 tools\mlphoto_xref.py --list
"""
from __future__ import annotations
import argparse, struct, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fw_locate as _fwl  # type: ignore

P05_BASE = 0x10F925E00
P06_BASE = 0x11C336000
P09_BASE = 0x11ECF6000

TARGETS = [
    ("REC_TEST_TYPE_HDR",      0x11E3D2178),
    ("M_HDR_EXPOSE_AUTO",      0x11E3D21B0),
    ("M_HDR_SAVE_ALL",         0x11E3D21F8),
    ("M_HDR_SAVE_HDR",         0x11E3D2268),
    ("vRecTest_StartTestHrs",  0x11E3D2390),
    ("vRecTest_StartTestNorm", 0x11E3D3378),
    ("rec_test_usage",         0x11E3D34C0),
    ("multi_expo",             0x11E3D3540),
    ("hdr_still",              0x11E3D35D0),
    ("lighten_blend",          0x11E3D3760),
    ("ce_imgpipe_hdr",         0x11E4194E0),
    ("IM_HDR_Init",            0x11E419D60),
    ("FSHDRDCTL",              0x11E4E6718),
    ("vRecTest_TaskMain",      0x11E3D3A70),
]


def _sext(v, bits):
    if v & (1 << (bits - 1)):
        return v - (1 << bits)
    return v


def load(part):
    return Path(_fwl.require_partition(part)).read_bytes()


def scan_adrp_add(blob, base):
    """Yield (adrp_off, add_off, resolved_va) for every ADRP+ADD pair."""
    n = len(blob)
    # pass 1: index ADRP by (page, rd) -> offsets
    adrps = {}
    i = 0
    mv = memoryview(blob)
    while i + 8 <= n:
        w = struct.unpack_from("<I", blob, i)[0]
        if (w & 0x9F000000) == 0x90000000:
            immlo = (w >> 29) & 0x3
            immhi = (w >> 5) & 0x7FFFF
            immlo_hi = (immhi << 2) | immlo
            imm = _sext(immlo_hi, 21)
            page = ((base + i) & ~0xFFF) + (imm << 12)
            rd = w & 0x1F
            adrps.setdefault((page, rd), []).append(i)
        i += 4
    # pass 2: ADD (imm) rn==rd
    out = []
    i = 0
    while i + 8 <= n:
        w = struct.unpack_from("<I", blob, i)[0]
        if (w & 0xFF800000) == 0x91000000:
            imm12 = (w >> 10) & 0xFFF
            shift = (w >> 22) & 0x3
            rn = (w >> 5) & 0x1F
            val = imm12 << (12 if shift == 1 else 0)
            va_of_add = base + i
            for page in (va_of_add & ~0xFFF, (va_of_add & ~0xFFF) + 0x1000, (va_of_add & ~0xFFF) - 0x1000):
                for a in adrps.get((page, rn), ()):
                    if a < i and i - a <= 8 * 4:
                        out.append((a, i, page + val))
        i += 4
    return out


def disasm_window(blob, base, off, before=48, after=64):
    try:
        import capstone
    except Exception:
        return []
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    start = max(0, off - before) & ~3
    end = min(len(blob), off + after)
    lines = []
    for ins in md.disasm(blob[start:end], base + start):
        mark = " <== " if ins.address == base + off else "    "
        lines.append("%016X%s%-8s %s" % (ins.address, mark, ins.mnemonic, ins.op_str))
    return lines


def build_index(blob, base):
    """resolved_va -> list of (adrp_off, add_off)"""
    idx = {}
    for adrp_off, add_off, resolved in scan_adrp_add(blob, base):
        idx.setdefault(resolved, []).append((adrp_off, add_off))
    return idx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vas", nargs="*", help="target VAs (hex)")
    ap.add_argument("--ctx", type=int, default=10, help="instructions of context")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    if a.list or not a.vas:
        print("known targets:")
        for n, v in TARGETS:
            print("  %-22s 0x%09X" % (n, v))
        if not a.vas:
            return 0

    p06 = load("p06")
    p09 = load("p09")
    blobs = [("p06", p06, P06_BASE), ("p09", p09, P09_BASE)]
    print("indexing p06 (%d bytes) + p09 (%d bytes)..." % (len(p06), len(p09)))
    indexes = [(name, b, bs, build_index(b, bs)) for name, b, bs in blobs]
    print("index ready")

    for hexva in a.vas:
        try:
            va = int(hexva, 0)
        except ValueError:
            print("bad va: %s" % hexva); continue
        blob = p06 if P06_BASE <= va < P06_BASE + len(p06) else p09
        base = P06_BASE if blob is p06 else P09_BASE
        o = va - base
        s = blob[o:o + 48].split(b"\x00")[0]
        print("=" * 78)
        print("TARGET 0x%09X  %r" % (va, s.decode("latin-1", "replace")))
        hits = 0
        for name, b, bs, idx in indexes:
            for adrp_off, add_off in idx.get(va, ()):
                hits += 1
                print("  [%s] adrp@0x%09X  code_va=0x%09X" % (name, bs + adrp_off, bs + adrp_off))
                for ln in disasm_window(b, bs, adrp_off, 4 * a.ctx, 4 * a.ctx):
                    print("      " + ln)
        if not hits:
            print("  no ADRP+ADD xref")
    return 0


if __name__ == "__main__":
    sys.exit(main())
