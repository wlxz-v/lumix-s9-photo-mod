#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mlraw14_writer.py —— 14-bit RAW 写出侧定位器（静态，只读固件）

目标：回答"静态 RAW 落盘这一侧有没有 14-bit 通道"，并把 DNG 写出器的
      BitsPerSample 取值来源追到常量/表。

产出：
  1. 由 refptrs（adrp+add）反查每个 BitsPerSample 字符串的引用代码点 → 找到打印/写入函数
  2. 反汇编 DNG 写出器关键区（0x11E59D900 附近）里的常量：14/12/0x0E/0x0C
  3. 枚举表确认：BitSize 名表 index（14BIT=3）、Compress 名表 index（COMPRESSED_DNG=4）
  4. 输出 JSON 供报告引用

用法：
  python tools/mlraw14_writer.py                 # 全跑
  python tools/mlraw14_writer.py refs            # 只做引用反查
  python tools/mlraw14_writer.py dump 0x11E59D900 0x600
  python tools/mlraw14_writer.py selftest
"""
import sys, os, json, struct, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fw_locate

B06 = 0x11C336000
B05 = 0x10F925E00
B09 = 0x11ECF6000
KIND_BASE = {"p05": B05, "p06": B06, "p09": B09}


def load():
    return {k: fw_locate.find_partition(k).read_bytes() for k in KIND_BASE}


def u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


def u64(d, o):
    return struct.unpack_from("<Q", d, o)[0]


def cstr(d, o, n=200):
    e = d.find(b"\x00", o)
    if e < 0 or e - o > n:
        e = o + n
    return "".join(chr(c) if 32 <= c < 127 else "." for c in d[o:e])


def dec_adrp(w):
    if (w & 0x9F000000) == 0x90000000:
        rd = w & 0x1F
        immlo = (w >> 29) & 3
        immhi = (w >> 5) & 0x7FFFF
        imm = (immhi << 2) | immlo
        if imm & 0x100000:
            imm -= 0x200000
        return rd, imm
    return None


def dec_add_imm(w):
    """add Xd,Xn,#imm  (64-bit)  or  add Wd,Wn,#imm (32-bit)"""
    if (w & 0xFF800000) == 0x91000000:
        rd = w & 0x1F
        rn = (w >> 5) & 0x1F
        imm = (w >> 10) & 0xFFF
        return ("x", rd, rn, imm)
    if (w & 0xFF800000) == 0x11000000:
        rd = w & 0x1F
        rn = (w >> 5) & 0x1F
        imm = (w >> 10) & 0xFFF
        return ("w", rd, rn, imm)
    return None


def find_refs(data, base, target_va, window=0x4000000):
    """
    扫 code：adrp Xd, page ; add Xd, Xd, #lo  → 目标 VA
    返回 [(va_of_adrp)]。覆盖 ±64MB 页范围（ADRP 范围）。
    """
    hits = []
    n = len(data) & ~3
    for off in range(0, n, 4):
        w0 = u32(data, off)
        a = dec_adrp(w0)
        if not a:
            continue
        rd, imm = a
        pc = base + off
        page = (pc & ~0xFFF) + (imm << 12)
        if abs(page - (target_va & ~0xFFF)) > window:
            continue
        # 允许 adrp 与 add 之间隔最多 3 条
        for k in range(1, 4):
            o2 = off + k * 4
            if o2 + 4 > len(data):
                break
            ad = dec_add_imm(u32(data, o2))
            if ad and ad[1] == rd:
                sz, rd2, rn, imm2 = ad
                if rn == rd and page + imm2 == target_va:
                    hits.append((pc, k, sz))
                break
    return hits


def ctx_window(data, base, va, before=8, after=10):
    off = va - base
    rows = []
    for k in range(-before, after + 1):
        o = off + k * 4
        if o < 0 or o + 4 > len(data):
            continue
        w = u32(data, o)
        rows.append({"va": hex(base + o), "w": f"{w:08x}"})
    return rows


def scan_consts(data, base, lo_va, hi_va, consts=(14, 12, 0x0E, 0x0C, 3, 4, 2)):
    """
    在 [lo_va,hi_va) 里找 movz wX,#c (c in consts) —— 用于 DNG 写出器的位深常量。
    """
    out = []
    lo, hi = lo_va - base, hi_va - base
    lo = max(0, lo); hi = min(len(data), hi)
    for off in range(lo, hi, 4):
        w = u32(data, off)
        if (w & 0x7F800000) == 0x52800000:  # movz w
            rd = w & 0x1F
            imm = (w >> 5) & 0xFFFF
            hw = (w >> 21) & 3
            v = imm << (16 * hw)
            if v in consts:
                out.append({"va": hex(base + off), "rd": rd, "val": v, "hw": hw})
    return out


def raw14_report():
    P = load()
    p06, p09, p05 = P["p06"], P["p09"], P["p05"]
    rep = {"bitsize_enum": {}, "compress_enum": {}, "bps_refs": [], "dng_region_consts": []}
    # 枚举名表
    for i in range(5):
        p = u64(p06, (0x11E074D70 - B06) + i * 8)
        rep["bitsize_enum"][i] = cstr(p06, p - B06, 16) if B06 <= p < B06 + len(p06) else hex(p)
    for i in range(12):
        p = u64(p06, (0x11E074D98 - B06) + i * 8)
        rep["compress_enum"][i] = cstr(p06, p - B06, 24) if B06 <= p < B06 + len(p06) else hex(p)
    # BitsPerSample 的引用
    for va in (0x11E59DAE8, 0x11E59DF72, 0x11E59DF89, 0x11E5A1585, 0x11E5A1A17, 0x11E5A1A2E):
        refs = find_refs(p06, B06, va)
        rep["bps_refs"].append({"str_va": hex(va), "text": cstr(p06, va - B06, 40),
                                "refs": [hex(r[0]) for r in refs]})
    # p09 的 BitsPerSample
    va = 0x11F2C92F9
    refs = find_refs(p09, B09, va)
    rep["bps_refs"].append({"str_va": hex(va), "text": cstr(p09, va - B09, 40),
                            "refs": [hex(r[0]) for r in refs], "part": "p09"})
    # DNG 写出器常量
    rep["dng_region_consts"] = scan_consts(p06, B06, 0x11E59D000, 0x11E5A3000)
    return rep


def selftest():
    P = load()
    # adrp 解码：adrp x0, #0  shape
    assert dec_adrp(0x90000000) == (0, 0)
    assert dec_add_imm(0x91000000) == ("x", 0, 0, 0)
    assert len(P["p06"]) > 30000000
    r = raw14_report()
    assert r["bitsize_enum"][3] == "14BIT", r["bitsize_enum"]
    assert r["compress_enum"][4] == "COMPRESSED_DNG", r["compress_enum"]
    print("selftest: adrp/add decode OK, enum tables OK (14BIT@3, COMPRESSED_DNG@4)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="all",
                    choices=["all", "refs", "dump", "selftest"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    if a.cmd == "selftest":
        sys.exit(selftest())
    P = load()
    if a.cmd == "dump":
        va = int(a.args[0], 0)
        ln = int(a.args[1], 0) if len(a.args) > 1 else 0x200
        kind = "p06" if B06 <= va < B06 + len(P["p06"]) else ("p05" if B05 <= va < B05 + len(P["p05"]) else "p09")
        d = P[kind]; base = KIND_BASE[kind]
        off = va - base
        print(f"// {kind} text @ {hex(va)}")
        s = "".join(chr(c) if 32 <= c < 127 else "." for c in d[off:off + ln])
        for i in range(0, len(s), 120):
            print(f"{hex(va+i)}: {s[i:i+120]}")
        sys.exit(0)
    r = raw14_report()
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    print(json.dumps(r, ensure_ascii=False, indent=1))
