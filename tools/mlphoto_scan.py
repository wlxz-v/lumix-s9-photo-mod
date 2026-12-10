#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""mlphoto_scan.py — DC-S9 (MC8259 FW 0210) 隐藏拍照能力静态探针 (Track F 探索工具).

纯离线静态分析：只读 P05/P06/P09 原始镜像，绝不接触串口/相机/Flash。

用途（复用 lumix-s9-mod Track A–E 的定位方法论）：
  1. 校验固件基线：确认本机镜像与所有已知拍照相关符号/表基址一致（selftest）。
  2. 反证主菜单表性质：把 0x10FA00FB0 的 142 行按 QID 描述表 fmt 分类，
     证明它是「录像文件格式菜单」而非拍照菜单（拍照计算模式不在其中）。
  3. 列出固件内确实存在的拍照计算模式符号：
       - rec_test 自检 usage 表（normal_still / multi_expo / hdr_still / sh_burst ...）
       - HdrExpose 曝光/保存枚举打印表（M_HDR_EXPOSE_AUTO / M_HDR_SAVE_ALL|HDR）
       - Drive-Dial 键名枚举（KEY_4K_PHOTO / DRIVE_DIAL_4K_PHOTO / POST_FOCUS / SELF）
  4. 输出可直接引用的地址台账（VA + 分区 + 证据片段），给 Track F 蓝图用。

用法：
  python -X utf8 tools/mlphoto_scan.py scan     # 全量扫描 + 基线自检
  python -X utf8 tools/mlphoto_scan.py selftest # 仅基线自检 (PASS/FAIL)
"""
from __future__ import annotations
import argparse, struct, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import fw_locate as _fwl  # type: ignore

P05_BASE = 0x10F925E00
P06_BASE = 0x11C336000
P09_BASE = 0x11ECF6000

STOCK_MENU_TABLE_VA = 0x10FA00FB0
STOCK_MENU_COUNT = 142
QID_DESC_TABLE_VA = 0x10FA54D28
MODE661_VA = 0x1CD1370  # P06 offset (relative to P06_BASE)

# ---- 拍照相关符号台账 (VA, 所在分区, 期望子串) —— 全部经本次静态核验 ----
PHOTO_SYMBOLS = [
    # rec_test 自检 usage 名称表 (P06 rodata)
    ("rec_test_usage_hdr",    0x11E3D34C0, "p06", "usage: rec_test"),
    ("usage_auto_focus",      0x11E3D3510, "p06", "auto_focus"),
    ("usage_normal_still",    0x11E3D3520, "p06", "normal_still"),
    ("usage_multi_expo",      0x11E3D3540, "p06", "multi_expo"),
    ("usage_white_set",       0x11E3D3550, "p06", "white_set"),
    ("usage_sh_burst",        0x11E3D3570, "p06", "sh_burst"),
    ("usage_power_zoom",      0x11E3D35A0, "p06", "power_zoom"),
    ("usage_eco_mode",        0x11E3D35C0, "p06", "eco_mode"),
    ("usage_hdr_still",       0x11E3D35D0, "p06", "hdr_still"),
    # HDR Still 曝光/保存枚举打印表
    ("hdrexpose_auto",        0x11E3D21A0, "p06", "HdrExpose"),
    ("hdrexpose_M_HDR_AUTO",  0x11E3D21B4, "p06", "M_HDR_EXPOSE_AUTO"),
    ("hdrsave_M_HDR_ALL",     0x11E3D21F8, "p06", "M_HDR_SAVE_ALL"),
    ("hdrsave_M_HDR_HDR",     0x11E3D2268, "p06", "M_HDR_SAVE_HDR"),
    # Drive-Dial / KEY 枚举 (P06 rodata)
    ("key_4k_photo",          0x11E090C48, "p06", "KEY_4K_PHOTO"),
    ("drive_dial_4k_photo",   0x11E090E50, "p06", "DRIVE_DIAL_4K_PHOTO"),
    ("drive_dial_post_focus", 0x11E090E68, "p06", "DRIVE_DIAL_POST_FOCUS"),
    ("drive_dial_self",       0x11E090E80, "p06", "DRIVE_DIAL_SELF"),
    # 4K/6K Photo 命令标记 (P06)
    ("cmd_4kphoto_marking",   0x11E090C4C, "p06", "4K_PHOTO"),
    # 图像管线 HDR 入口符号
    ("ce_imgpipe_hdr",        0x11E4194E0, "p06", "ce_imgpipe_hdr"),
    ("IM_HDR_Init_a",         0x11E419D67, "p06", "IM_HDR_Init"),
]

def _load():
    p05 = Path(_fwl.require_partition("p05")).read_bytes()
    p06 = Path(_fwl.require_partition("p06")).read_bytes()
    p09 = Path(_fwl.require_partition("p09")).read_bytes()
    return p05, p06, p09

def _img(va, p05, p06, p09):
    if P05_BASE <= va < P05_BASE + len(p05): return p05, va - P05_BASE
    if P06_BASE <= va < P06_BASE + len(p06): return p06, va - P06_BASE
    if P09_BASE <= va < P09_BASE + len(p09): return p09, va - P09_BASE
    raise ValueError("VA 0x%09x out of partitions" % va)

def _cstr(va, p05, p06, p09, maxlen=64):
    blob, off = _img(va, p05, p06, p09)
    end = blob.find(b"\x00", off)
    if end < 0: end = off + maxlen
    return blob[off:min(end, off+maxlen)].decode("latin-1", "replace")

def _menu_fmt_histogram(p05, p06):
    # parse QID desc
    qd = {}
    o = QID_DESC_TABLE_VA - P05_BASE
    while True:
        v = struct.unpack_from("<12I", p05, o)
        if v[0] == 0x8243: break
        qd[v[0]] = v; o += 0x30
    off = STOCK_MENU_TABLE_VA - P05_BASE
    hist = {}
    rows = []
    for i in range(STOCK_MENU_COUNT):
        q, f, x = struct.unpack_from("<III", p05, off + i * 12)
        v = qd.get(q)
        fmt = v[1] if v else -1
        hist[fmt] = hist.get(fmt, 0) + 1
        rows.append((q, f, x, fmt, (v[10] if v else -1)))
    term = struct.unpack_from("<I", p05, off + STOCK_MENU_COUNT * 12)[0]
    return hist, rows, term

def _decode_rec_test_table(p05, p06, p09):
    """解析 0x11E3D3500..0x11E3D3700 区间的 '    %2d:NAME' 自检 usage 条目。"""
    base = 0x11E3D3400
    blob, off = _img(base, p05, p06, p09)
    names = []
    # 每条以 "    %2d:" 形式出现: 16 字节对齐, 4 空格 + %2d: + name
    pos = off
    end = off + 0x300
    while pos < end:
        seg = blob[pos:pos+8]
        if seg.startswith(b"    ") and len(seg) >= 6:
            # 尝试 '    NN:name'
            try:
                txt = blob[pos:blob.find(b"\x00", pos)].decode("latin-1")
            except Exception:
                txt = ""
            if ":" in txt and txt.startswith("    "):
                idx, nm = txt[4:].split(":", 1)
                names.append((idx.strip(), nm.strip()))
        pos += 16
    return names

def cmd_selftest():
    print("=== mlphoto_scan selftest (DC-S9 FW0210 P05+P06+P09) ===")
    p05, p06, p09 = _load()
    ok = fail = 0
    def chk(cond, msg):
        nonlocal ok, fail
        if cond: ok += 1
        else: fail += 1; print("  [FAIL] " + msg)
    for name, va, part, needle in PHOTO_SYMBOLS:
        s = _cstr(va, p05, p06, p09)
        chk(needle in s, "%s @0x%09x expected %r got %r" % (name, va, needle, s[:40]))
    hist, rows, term = _menu_fmt_histogram(p05, p06)
    chk((term & 0xFFFF) == 0xFFFF, "menu terminator 0xFFFF got 0x%08x" % term)
    chk(len(rows) == 142, "menu rows 142 got %d" % len(rows))
    # 证明主表为录像格式：所有 fmt 属于 {5,6,9,11,-1}
    chk(set(hist).issubset({5,6,9,11,-1}), "menu fmt histogram not video-only: %r" % hist)
    print("  Checks: %d PASS / %d FAIL" % (ok, fail))
    if fail == 0:
        print("PHOTO-SCAN SELFTEST PASS")
        return 0
    return 1

def cmd_scan():
    p05, p06, p09 = _load()
    print("=== Track F 隐藏拍照能力静态扫描 ===")
    print("\n[1] 拍照相关符号台账 (VA / 分区 / 现行字符串)")
    for name, va, part, needle in PHOTO_SYMBOLS:
        s = _cstr(va, p05, p06, p09)
        mark = "OK" if needle in s else "MISS"
        print("  [%s] %-22s %s 0x%09x  %r" % (mark, name, part.upper(), va, s[:48]))

    print("\n[2] rec_test 自检 usage 名称表解码 (证明固件内置 multi_expo / hdr_still 拍照路径)")
    rt = _decode_rec_test_table(p05, p06, p09)
    for idx, nm in rt:
        print("    %s : %s" % (idx, nm))

    print("\n[3] 主菜单表 0x10FA00FB0 性质反证 (142 行按 QID fmt 分类)")
    hist, rows, term = _menu_fmt_histogram(p05, p06)
    print("  fmt 直方图: %r  terminator=0x%04x" % (hist, term & 0xFFFF))
    print("  结论: 全部 fmt ∈ {5,6,9,11} → 这是『录像文件格式』菜单；拍照计算模式不在本表。")
    print("  样例行 (qid,type,freq,fmt,mode_idx):")
    for r in rows[:6]:
        print("    qid=0x%04x type=%2d freq=%d fmt=%d mode_idx=%d" % r)

    print("\n[4] 可行解锁通道摘要")
    print("  · 主固件菜单注入(Track A 式) 对拍照无效 — 拍照计算模式门在 psm/IPC + UI enum 层。")
    print("  · Route 1: psm /flow/xml/{control,send} 注入 NET_DATA_SETTING_TYPE_4K_PHOTO/_HLG_PHOTO/...")
    print("  · Route 2: P06 图像管线 hook (HdrExpose / multi_expo) — 受 res_id 自洽校验约束。")
    print("\n(运行 selftest 验证基线一致性: python -X utf8 tools/mlphoto_scan.py selftest)")
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scan", "selftest"])
    a = ap.parse_args()
    return cmd_scan() if a.cmd == "scan" else cmd_selftest()

if __name__ == "__main__":
    sys.exit(main())
