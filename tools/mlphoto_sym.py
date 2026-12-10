#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# mlphoto_sym.py - locate the CODE that uses a given rodata string (S9 firmware).
# string VA -> qword literal-pool slots holding it -> ADRP+LDR / ADRP+ADD loaders -> function.
from __future__ import annotations
import argparse, struct, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fw_locate as _fwl  # type: ignore

P06_BASE = 0x11C336000
P09_BASE = 0x11ECF6000


def _sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def load(part):
    return Path(_fwl.require_partition(part)).read_bytes()


def index_adrp(blob, base):
    idx = {}
    n = len(blob)
    i = 0
    while i + 4 <= n:
        w = struct.unpack_from("<I", blob, i)[0]
        if (w & 0x9F000000) == 0x90000000:
            imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 0x3)
            page = ((base + i) & ~0xFFF) + (_sext(imm, 21) << 12)
            idx.setdefault((page, w & 0x1F), []).append(i)
        i += 4
    return idx


def find_loaders(blob, base, adrp_idx, target):
    n = len(blob)
    i = 0
    while i + 4 <= n:
        w = struct.unpack_from("<I", blob, i)[0]
        cur_page = (base + i) & ~0xFFF
        if (w & 0xFF800000) == 0x91000000:
            imm12 = (w >> 10) & 0xFFF
            shift = (w >> 22) & 0x3
            rn = (w >> 5) & 0x1F
            val = imm12 << (12 if shift == 1 else 0)
            for p in (cur_page, cur_page + 0x1000, cur_page - 0x1000):
                for a in adrp_idx.get((p, rn), ()):
                    if a < i and i - a <= 24 and p + val == target:
                        yield i, "adrp+add", a
        elif (w & 0xFFC00000) == 0xF9400000:
            imm12 = (w >> 10) & 0xFFF
            rn = (w >> 5) & 0x1F
            for p in (cur_page, cur_page + 0x1000, cur_page - 0x1000):
                for a in adrp_idx.get((p, rn), ()):
                    if a < i and i - a <= 24 and p + imm12 * 8 == target:
                        yield i, "adrp+ldr", a
        i += 4


def disasm(blob, base, off, before=64, after=96):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    start = max(0, off - before) & ~3
    end = min(len(blob), off + after)
    out = []
    for ins in md.disasm(blob[start:end], base + start):
        mark = ">>" if ins.address == base + off else "  "
        out.append("%s %016X  %-8s %s" % (mark, ins.address, ins.mnemonic, ins.op_str))
    return out


def cstr(blob, base, va, n=64):
    o = va - base
    if o < 0 or o >= len(blob):
        return "<out of image>"
    return blob[o:o + n].split(b"\x00")[0].decode("latin-1", "replace")


def pools_for(blob, base, string_va, limit=6):
    q = struct.pack("<Q", string_va)
    out = []
    i = blob.find(q)
    while i >= 0 and len(out) < limit:
        out.append(base + i)
        i = blob.find(q, i + 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("va", nargs="?")
    ap.add_argument("--name")
    ap.add_argument("--part", default="p06")
    a = ap.parse_args()

    blob = load(a.part)
    base = P06_BASE if a.part == "p06" else P09_BASE

    if a.name:
        i = blob.find(a.name.encode())
        if i < 0:
            print("string not found in %s" % a.part)
            return 2
        va = base + i
        print("string %r at 0x%09X" % (a.name, va))
    elif a.va:
        va = int(a.va, 0)
    else:
        ap.error("give a VA or --name")

    print("target string: %r" % cstr(blob, base, va))
    pools = pools_for(blob, base, va)
    print("pool slots: %s" % (", ".join("0x%09X" % p for p in pools) or "none"))

    idx = index_adrp(blob, base)
    done = set()
    for p in pools:
        for off, kind, adrp_off in find_loaders(blob, base, idx, p):
            if off in done:
                continue
            done.add(off)
            print("-" * 74)
            print("code 0x%09X loads pool 0x%09X via %s (adrp 0x%09X)" % (base + off, p, kind, base + adrp_off))
            for ln in disasm(blob, base, off):
                print("   " + ln)
    if not done:
        print("no loader found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
