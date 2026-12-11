#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""mlphoto_caps_map.py - 拍照侧"同路径激活"静态能力图谱 (TrackF)

从 S9 固件 P06 重新生成：
  - evm 事件名↔事件号表（含 DRIVE_DIAL_* 拨盘档位、KEY_* 键位）
  - 拍照参数结构体的字段锚点（ccd_mon_out / sDriveInfo / rec_prm / sHrsRecRawPrm / filter_prm）

用法:
  python mlphoto_caps_map.py events     # 事件名->id
  python mlphoto_caps_map.py structs    # 参数结构体字段锚点
  python mlphoto_caps_map.py all        # 默认
"""
import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fw_locate

NAMES_LO = 0x11E090810
NAMES_HI = 0x11E0911D0


def load_p6():
    d = fw_locate.find_partition("p06").read_bytes()
    return d, 0x11C336000


def rdstr(d, B, va):
    o = va - B
    if o < 0 or o >= len(d):
        return None
    e = d.find(b"\x00", o)
    if e < 0 or e - o > 60:
        return None
    try:
        t = d[o:e].decode("ascii")
    except Exception:
        return None
    return t if t and all(32 <= ord(c) < 127 for c in t) else None


def enum_names(d, B):
    out = []
    cur = NAMES_LO - B
    end = NAMES_HI - B
    while cur < end:
        e = d.find(b"\x00", cur)
        if e < 0 or e > end:
            break
        s = d[cur:e]
        if len(s) >= 2:
            try:
                t = s.decode("ascii")
            except Exception:
                t = None
            if t and all(32 <= ord(c) < 127 for c in t):
                out.append((B + cur, t))
                cur = e + 1
                continue
        cur = e + 1
    return out


def find_qref(d, val):
    pat = struct.pack("<Q", val)
    res = []
    i = 0
    while True:
        k = d.find(pat, i)
        if k < 0:
            break
        res.append(k)
        i = k + 1
    return res


def cmd_events(_):
    d, B = load_p6()
    print("== evm event table: name -> id (from P06) ==")
    for va, name in enum_names(d, B):
        rs = find_qref(d, va)
        ids = []
        for k in rs:
            if k >= 8:
                idv = struct.unpack_from("<I", d, k - 8)[0]
                ids.append(idv)
        if ids:
            idv = ids[0]
            print("  %-26s id=0x%-8x (%d)" % (name, idv, idv))
    print("\n(DRIVE_DIAL_* 的 id 即拨盘档位枚举值: BURST=0 SINGLE=2 SELF=3 INTERVAL=4 "
          "4K_PHOTO=5 POST_FOCUS=6 BURST2=7 HIGHRESOSHOT=8)")


ANCHORS = [
    (0x11E08870E, "sDriveInfo (eSensorMode/eCcdMode/eSyncMode/eLcdMode/ulSyncOutFps/eFlicker)"),
    (0x11E3DE2BE, "sHrsRecRawPrm.eHrsRecRawKind (IPUPM; HRS raw kind; sfw_front_processing_seq_hrs.c)"),
    (0x11E3E1095, "rec_prm (unImageID / unPictSize)"),
    (0x11E3DEB01, "filter_prm (PhotoStyle filter params: bFilterOn/unContrast/unPictSize)"),
    (0x11E0755FB, "ccd_mon_out->sRawBitInfo (eStillSensorMode / eStillFinalOutputRawBitSize / ePpmWriteBitSize / ePpmWriteRawCompress)"),
]


def win(d, B, va, before=50, after=240):
    o = va - B
    s = d[max(0, o - before):o + after]
    out = []
    run = ""
    for ch in s:
        if 32 <= ch < 127:
            run += chr(ch)
        else:
            if run:
                out.append(run)
                run = ""
    if run:
        out.append(run)
    return out


def cmd_structs(_):
    d, B = load_p6()
    print("== photo param struct field anchors (P06) ==")
    for va, title in ANCHORS:
        print("\n### 0x%x  %s" % (va, title))
        for line in win(d, B, va):
            print("   " + line)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("events", "all"):
        cmd_events(None)
    if what in ("structs", "all"):
        cmd_structs(None)


if __name__ == "__main__":
    main()
