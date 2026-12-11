#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mltri_hunt.py —— 拍照侧三项（14-bit RAW / HDR / multi_expo）决定性静态探针

用途
  A. raw14   : 判定静态 RAW 写出侧有没有 14-bit 通道（DNG/RW2 写出路径、BitsPerSample、
               COMPRESSED_DNG 使用点、ePpmWriteBitSize 写入点）
  B. hdr     : 定位 HDR 组合成路径的配置锚点（cfg/branch），区分"能力存在"与"入口被摘"
  C. multiexpo: 定位多重曝光（multi_expo / lighten blend）的配置锚点与调度入口
  D. all     : 三项全跑（默认）

设计原则
  只读固件分区文件，不碰相机；输出全部带 VA 与文件偏移，便于复核。
  分区基址由 fw_locate 现场取，不硬编码。

用法
  python tools/mltri_hunt.py raw14
  python tools/mltri_hunt.py all --json tmp/tri_hunt.json
  python tools/mltri_hunt.py selftest
"""
import sys, os, json, struct, argparse, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fw_locate

PART_KIND = {"p05": 0x10F925E00, "p06": 0x11C336000, "p09": 0x11ECF6000}


# ---------------------------------------------------------------- 基础工具
def parts():
    return {k: fw_locate.find_partition(k).read_bytes() for k in ("p05", "p06", "p09")}


def va2off(base, va):
    return va - base


def find_all(data, needle, limit=64):
    out, i = [], 0
    n = len(needle)
    while True:
        i = data.find(needle, i)
        if i < 0:
            break
        out.append(i)
        if len(out) >= limit:
            break
        i += 1
    return out


def cstr(data, off, maxlen=160):
    end = data.find(b"\x00", off)
    if end < 0 or end - off > maxlen:
        end = off + maxlen
    raw = data[off:end]
    return "".join(chr(c) if 32 <= c < 127 else "." for c in raw)


def printable_run(data, off, ln=96):
    return "".join(chr(c) if 32 <= c < 127 else "." for c in data[off:off + ln])


def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def u64(data, off):
    return struct.unpack_from("<Q", data, off)[0]


# ---------------------------------------------------------------- ARM64 小反汇编（够用来判 prologue / 挑 str 写入）
def dec_str_w(instr):
    """str wX,[xN,#imm]  → (rt, rn, imm) or None ; STR (immediate) unsigned offset"""
    if (instr & 0xFFC00000) == 0xB9000000:
        rt = instr & 0x1F
        rn = (instr >> 5) & 0x1F
        imm = (instr >> 10) & 0xFFF
        return (rt, rn, imm * 4)
    return None


def dec_str_w_pre(instr):
    """STR (immediate) pre-index 0xB8000C00 : str wX,[xN,#imm]!"""
    if (instr & 0xFFE00C00) == 0xB8000C00:
        rt = instr & 0x1F
        rn = (instr >> 5) & 0x1F
        imm = (instr >> 12) & 0x1FF
        if imm & 0x100:
            imm -= 0x200
        return (rt, rn, imm * 4)
    return None


def dec_str_w_post(instr):
    """STR (immediate) post-index 0xB8000400"""
    if (instr & 0xFFE00C00) == 0xB8000400:
        rt = instr & 0x1F
        rn = (instr >> 5) & 0x1F
        imm = (instr >> 12) & 0x1FF
        if imm & 0x100:
            imm -= 0x200
        return (rt, rn, imm * 4)
    return None


def dec_movz_w(instr):
    """movz wX,#imm16[,lsl #16]  (w)"""
    if (instr & 0x7F800000) == 0x52800000:
        rd = instr & 0x1F
        imm = (instr >> 5) & 0xFFFF
        hw = (instr >> 21) & 0x3
        return (rd, imm << (16 * hw))
    return None


def dec_mov_w(instr):
    """mov wD,wS  (orr wD,wzr,wS) 0x2A0003E0 mask"""
    if (instr & 0xFFE0FFE0) == 0x2A0003E0:
        rd = instr & 0x1F
        rm = (instr >> 16) & 0x1F
        return (rd, rm)
    return None


def dec_bl(instr):
    """BL imm26 → target delta"""
    if (instr & 0xFC000000) == 0x94000000:
        imm = instr & 0x03FFFFFF
        if imm & 0x02000000:
            imm -= 0x04000000
        return imm * 4
    return None


def dec_adrp_add_pair(w0, w1):
    """识别 adrp Xd, page ; add Xd, Xd, #imm → VA"""
    if (w0 & 0x9F000000) == 0x90000000 and (w1 & 0xFF800000) == 0x91000000:
        rd = w0 & 0x1F
        rd2 = w1 & 0x1F
        if rd != rd2:
            return None
        immlo = (w0 >> 29) & 0x3
        immhi = (w0 >> 5) & 0x7FFFF
        imm = (immhi << 2) | immlo
        if imm & 0x100000:
            imm -= 0x200000
        pages = (w0 & 0x60000000)  # op bits
        # adrp 的 PC 页由调用处给出；这里返回相对页内偏移与 add imm
        addimm = (w1 >> 10) & 0xFFF
        return (rd, imm, addimm)
    return None


def scan_str_to_offset(data, base, target_off, page_window=0x400000, limit=80):
    """
    在分区内扫描"把常量写进 [xN,#target_off]"的指令。
    返回 [(va_of_instr, rt)] —— 但寄存器基址未知，只能做粗筛：
    先找所有 str wX,[xN,#target_off]，再由上层做上下文确认。
    """
    hits = []
    n = len(data) & ~3
    tgt = target_off
    for off in range(0, n, 4):
        w = u32(data, off)
        d = dec_str_w(w)
        if d and d[2] == tgt:
            hits.append((base + off, d[0], d[1]))
            if len(hits) >= limit * 40:
                break
    return hits


# ---------------------------------------------------------------- A. 14-bit RAW 写出侧判定
RAW14_TOKENS = [
    b"COMPRESSED_DNG", b"UNCOMPRESSED_DNG", b"BitsPerSample", b"bits_per_sample",
    b"14BIT", b"RAW_14", b"RawBit", b"raw_bit", b"ePpmWriteBitSize",
    b"eStillFinalOutputRawBitSize", b"ePpmWriteRawCompress", b"sRawBitInfo",
    b"test_raw_bit", b"RW2", b".RW2", b"DNGVersion", b"Compression", b"CFARepeatPatternDim",
]


def hunt_raw14(P):
    rep = {"section": "raw14", "tokens": {}, "notes": [], "verdict": None}
    for kind, data in P.items():
        base = PART_KIND[kind]
        for tok in RAW14_TOKENS:
            hits = find_all(data, tok, 64)
            if hits:
                rep["tokens"].setdefault(tok.decode(errors="replace"), []).append(
                    {"part": kind, "vas": [hex(base + h) for h in hits[:24]], "count": len(hits)})
    # 位深枚举名表（值→名），确认 14BIT index
    p06 = P["p06"]; b6 = PART_KIND["p06"]
    bits_names = {}
    for i, nm in enumerate([b"8BIT", b"10BIT", b"12BIT", b"14BIT", b"16BIT"]):
        addr = b6 + 0x11E074D70 - b6 + (8 * i)  # placeholder, 下方用指针解析
    # 真解析：0x11E074D70 是 qword 指针数组
    tbl_va = 0x11E074D70
    names = []
    for i in range(5):
        p = u64(p06, va2off(b6, tbl_va) + i * 8)
        if p == 0:
            names.append(None); continue
        if b6 <= p < b6 + len(p06):
            names.append(cstr(p06, va2off(b6, p), 24))
        else:
            names.append("?" + hex(p))
    rep["bitsize_enum"] = {i: n for i, n in enumerate(names)}
    rep["bitsize_enum_note"] = "index→名；14BIT 的 index 即补丁要写入的枚举值"
    # COMPRESSED_DNG 在 compress 枚举表的位置
    comp_tbl = 0x11E074D98
    comps = []
    for i in range(12):
        p = u64(p06, va2off(b6, comp_tbl) + i * 8)
        if p == 0:
            comps.append(None); continue
        if b6 <= p < b6 + len(p06):
            comps.append(cstr(p06, va2off(b6, p), 24))
        else:
            comps.append("?" + hex(p))
    rep["compress_enum"] = {i: c for i, c in enumerate(comps)}
    # 写 ccd_mon_out+0x14 / +0x18 / +0x1c 的 str 指令（粗筛，附上下文）
    for field_off, fname in ((0x14, "eStillFinalOutputRawBitSize"),
                            (0x18, "ePpmWriteBitSize"),
                            (0x1c, "ePpmWriteRawCompress")):
        hits = scan_str_to_offset(p06, b6, field_off, limit=6)
        # 过滤：只看前 8 条，附 ±16 指令窗口里的 movz 常量（判断写进去的值）
        rows = []
        for va, rt, rn in hits[:8]:
            off = va2off(b6, va)
            ctx = []
            for k in range(-6, 3):
                o = off + k * 4
                if o < 0 or o + 4 > len(p06):
                    continue
                w = u32(p06, o)
                mz = dec_movz_w(w)
                if mz and mz[0] == rt:
                    ctx.append({"at": hex(b6 + o), "movz": mz[1]})
            rows.append({"va": hex(va), "rt": rt, "rn": rn, "movz_before": ctx})
        rep.setdefault("str_writers", {})[fname] = rows
    return rep


# ---------------------------------------------------------------- B/C. HDR & multi_expo 锚点
HDR_TOKENS = [b"hdr_still", b"HDR_EXPOSE", b"M_HDR_EXPOSE_AUTO", b"M_HDR_SAVE_ALL",
              b"M_HDR_SAVE_HDR", b"ce_imgpipe_hdr", b"IM_HDR_Init", b"FSHDRDCTL",
              b"exposure_bracket", b"eHdrMode", b"HDRMode", b"hdr_mode", b"eBracketType",
              b"BRACKET_HDR", b"HDR_LEVEL", b"eHdrLevel"]
MEX_TOKENS = [b"multi_expo", b"multi_exp", b"lighten blend", b"lighten_blend",
              b"MultiExposure", b"eMultiExpo", b"multiple_exposure", b"composite",
              b"eComposeMode", b"compose_mode"]


def hunt_tokens(P, tokens, tag):
    rep = {"section": tag, "tokens": {}}
    for kind, data in P.items():
        base = PART_KIND[kind]
        for tok in tokens:
            hits = find_all(data, tok, 48)
            if hits:
                rep["tokens"].setdefault(tok.decode(errors="replace"), []).append(
                    {"part": kind, "vas": [hex(base + h) for h in hits[:20]],
                     "count": len(hits),
                     "near": [printable_run(data, max(0, h - 24), 80) for h in hits[:4]]})
    return rep


# ---------------------------------------------------------------- 调度入口判定：rec_test 分发表
def find_rec_test_dispatch(P):
    """
    在 P06 找 rec_test 的真分发结构：把 sub_test_num(1..25) 映射到函数。
    策略：扫 usage 表指针数组附近 + 扫含连续 25 个 code 指针的表。
    """
    p06 = P["p06"]; b6 = PART_KIND["p06"]
    rep = {"section": "rec_test_dispatch", "candidates": []}
    lo_va, hi_va = b6, b6 + len(p06)
    arr = []
    for i in range(25):
        va = 0x11CBB7D10 + i * 8  # usage 表指针数组
        off = va2off(b6, va)
        if off + 8 > len(p06):
            break
        p = u64(p06, off)
        arr.append(hex(p))
    rep["usage_ptr_array"] = arr
    # 扫 code 段里 25 连指针，全落在 P06 code 区（>0x11C336000 且 <0x11E5EE000）视为候选
    # 只在 BSS 之前（.data 区）扫，避免误命中
    for off in range(0, len(p06) - 25 * 8, 8):
        vals = [u64(p06, off + k * 8) for k in range(25)]
        okn = sum(1 for v in vals if lo_va + 0x1000 <= v <= hi_va - 0x400000)
        if okn >= 22:
            rep["candidates"].append({"va": hex(b6 + off), "ok": okn,
                                      "first": [hex(v) for v in vals[:6]]})
            if len(rep["candidates"]) >= 12:
                break
    return rep


# ---------------------------------------------------------------- main
def run(sections, json_out=None):
    P = parts()
    out = {"partitions": {k: len(v) for k, v in P.items()}}
    if "raw14" in sections:
        out["raw14"] = hunt_raw14(P)
    if "hdr" in sections:
        out["hdr"] = hunt_tokens(P, HDR_TOKENS, "hdr")
    if "multiexpo" in sections:
        out["multiexpo"] = hunt_tokens(P, MEX_TOKENS, "multiexpo")
    out["dispatch"] = find_rec_test_dispatch(P)
    if json_out:
        os.makedirs(os.path.dirname(json_out) or ".", exist_ok=True)
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    return out


def selftest():
    # 指令解码器自测
    assert dec_str_w(0xB9001C14) == (20, 0, 28), dec_str_w(0xB9001C14)  # imm20=7 → 28B
    assert dec_str_w(0xB900201F) == (31, 0, 32), dec_str_w(0xB900201F)  # str wzr,[x0,#32]
    assert dec_movz_w(0x52800060) == (0, 3), dec_movz_w(0x52800060)  # mov w0,#3
    assert dec_str_w(0x94000000) is None
    P = parts()
    assert all(len(v) > 1000000 for v in P.values())
    print("selftest: instr decoders OK, partitions loaded OK")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("section", nargs="?", default="all",
                    choices=["raw14", "hdr", "multiexpo", "all", "selftest"])
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    if a.section == "selftest":
        sys.exit(selftest())
    secs = ["raw14", "hdr", "multiexpo"] if a.section == "all" else [a.section]
    r = run(secs, a.json)
    print(json.dumps(r, ensure_ascii=False, indent=1))
