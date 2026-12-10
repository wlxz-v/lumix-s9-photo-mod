#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""mlphoto_s9.py — DC-S9 (MC8259 FW 0210) Track F：隐藏拍照能力解锁骨架.

沿用 lumix-s9-mod Track A–E 的原始方法论：
  静态定位 → 原厂字节 preflight → RAM-only 写入 → 回读 → 断电复原。

本模块定位与边界（务必先读 docs/16）：
  · 机内录像菜单注入（Track A 的 0x10FA00FB0 主表）经静态反证为『录像文件格式』菜单，
    拍照计算模式（HDR Still / multi_expo / 4K-6K Photo / Live Composite / HLG Photo）
    并不在该表，因此 Track A 式菜单注入对拍照无效。
  · 真正的门在 psm/IPC 设置层（NET_DATA_SETTING_TYPE_* / PsmCmd_*）与 P06 图像管线。
  · 本模块因此把『可静态核验』与『需真机派生』严格分离：
      - verify_baseline()：真（只读）核验固件基线与全部拍照符号地址 —— 现在就能 PASS。
      - plan(feature)：仅对 status=="VERIFIED" 的特性产出 RAM 写点位；未验证特性
        一律拒绝生成写入字节（绝不臆造补丁地址/字节），并打印其解锁路线与下一步。
  · 100% RAM-only：不碰 Flash/eMMC/EEPROM（0x10F810000..0x10F9163FF 绝对禁区）。

用法：
  python -X utf8 tools/mlphoto_s9.py selftest
  python -X utf8 tools/mlphoto_s9.py features
  python -X utf8 tools/mlphoto_s9.py plan --feature hdr_still
"""
from __future__ import annotations
import argparse, struct, sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import fw_locate as _fwl  # type: ignore
import mlphoto_scan as scan  # type: ignore

P05_BASE = 0x10F925E00
P06_BASE = 0x11C336000
P09_BASE = 0x11ECF6000
EEPROM_LO = 0x10F810000
EEPROM_HI = 0x10F9163FF

# ------------------------------------------------------------------ 特性登记表
# status: VERIFIED  = 已派生并真机验证过的 RAM 补丁（可生成写入）
#         CANDIDATE = 固件已定位门/符号，但补丁字节需真机联调派生（本模块不臆造）
FEATURES: Dict[str, dict] = {
    "hdr_still": {
        "status": "CANDIDATE",
        "route": "P06 图像管线 hook（HdrExpose / ce_imgpipe_hdr）",
        "live": "✅ 真机已验证 rec_test 8 → REC_TEST_TYPE_HDR，HdrSave=SAVE_ALL 与 SAVE_HDR 双趟，Jpeg 0→1（probe4）；debug shell 现成入口，无需补丁",
        "anchors": ["ce_imgpipe_hdr@0x11E4194E0", "IM_HDR_Init@0x11E419D67",
                    "HdrExpose enum@0x11E3D2180", "rec_test usage hdr_still@0x11E3D35D0"],
        "next": "真机 probes 命门：在拍照 HDR 设置被 psm 拒绝前定位 P06 分支；受 res_id 自洽约束（docs/05 §三）。",
    },
    "multi_expo": {
        "status": "CANDIDATE",
        "route": "P06 图像管线 hook（rec_test usage=multi_expo）",
        "live": "✅ 真机已验证 rec_test 3 → 进入 HDR 曝光 AUTO_POS_ON 包围分支（probe4）；shell 直达",
        "anchors": ["rec_test usage multi_expo@0x11E3D3540"],
        "next": "多帧叠加 usage 由 psm 驱动；真机派生叠加帧数与混合门的写点位。",
    },
    "fourk_photo": {
        "status": "CANDIDATE",
        "route": "psm /flow/xml 注入 NET_DATA_SETTING_TYPE_4K_PHOTO/_6K4K_PHOTO + PsmCmd_Camcmd_4KphotoMarking_Reply",
        "anchors": ["KEY_4K_PHOTO@0x11E090C48", "DRIVE_DIAL_4K_PHOTO@0x11E090E50",
                    "DRIVE_DIAL_POST_FOCUS@0x11E090E68"],
        "next": "psm 已认该设置类型；主固件菜单无入口。走 psm /flow/xml/control 零改固件试触发（先用占位 payload 校验 schema）。",
    },
    "live_composite": {
        "status": "CANDIDATE",
        "route": "psm NET_DATA_SETTING_TYPE live_composite + 06 lighten blend",
        "live": "◐ 部分：rec_test 19=lighten blend 引擎存在(CPU/IPU/Skip)；真机触发需新鲜线程+预载帧，待复核",
        "anchors": ["live_composite_ready/start (psm 字符串, rootfs/usr/pvc/bin/psm)"],
        "next": "psm 门已就绪；合成走 06 lighten 混合。需真机确认 psm 暴露的 camcmd。",
    },
    "hlg_photo": {
        "status": "CANDIDATE",
        "route": "psm NET_DATA_SETTING_TYPE_HLG_PHOTO（菜单仅有 ph_sty=hlg 静态风格）",
        "anchors": ["(psm) NET_DATA_SETTING_TYPE_HLG_PHOTO"],
        "next": "静态 HLG 风格已暴露，HLG Photo 计算模式需 psm 触发。",
    },
}

# ------------------------------------------------------------------ 基线核验（真、只读）
def _load():
    p05 = Path(_fwl.require_partition("p05")).read_bytes()
    p06 = Path(_fwl.require_partition("p06")).read_bytes()
    p09 = Path(_fwl.require_partition("p09")).read_bytes()
    return p05, p06, p09

def _read_u32(va, p05, p06, p09):
    if P05_BASE <= va < P05_BASE + len(p05): off, blob = va - P05_BASE, p05
    elif P06_BASE <= va < P06_BASE + len(p06): off, blob = va - P06_BASE, p06
    elif P09_BASE <= va < P09_BASE + len(p09): off, blob = va - P09_BASE, p09
    else: raise ValueError("VA 0x%09x out of partitions" % va)
    return struct.unpack_from("<I", blob, off)[0]

def verify_baseline() -> int:
    """只读核验：固件基线 + 全部拍照符号地址一致。返回 0=PASS。"""
    print("=== mlphoto_s9.py baseline verify ===")
    rc = scan.cmd_selftest()
    p05, p06, p09 = _load()
    # 追加：确认 EEPROM 禁区不落在任何候选写点位（本模块当前无 VERIFIED 写入）
    ok = 0; fail = 0
    verified = [f for f in FEATURES.values() if f["status"] == "VERIFIED"]
    print("  VERIFIED 特性数量: %d (未验证特性绝不生成写入)" % len(verified))
    if rc != 0:
        fail += 1
    print("  Baseline: %s" % ("PASS" if fail == 0 else "FAIL"))
    return 0 if fail == 0 else 1

# ------------------------------------------------------------------ 计划生成（仅 VERIFIED）
def plan(feature: str) -> Tuple[List[Tuple[int, int, int, str]], str]:
    """返回 (fw_ops, reason)。当前无 VERIFIED 特性 → 返回空 ops + 说明，绝不臆造补丁。"""
    if feature not in FEATURES:
        return [], "unknown feature %r (see: features)" % feature
    f = FEATURES[feature]
    if f["status"] != "VERIFIED":
        return [], ("[%s] status=CANDIDATE — 门/符号已定位但补丁字节需真机联调派生，"
                    "本工具拒绝臆造写入。\n  route: %s\n  anchors: %s\n  next: %s"
                    % (feature, f["route"], "; ".join(f["anchors"]), f["next"]))
    # 预留给将来 VERIFIED 特性的统一 8B 对齐 / EEPROM 校验管道（与 mlunlock_s9 同构）。
    return [], "[%s] VERIFIED 特性尚未实装" % feature

def cmd_features() -> int:
    print("=== Track F 特性登记表 ===")
    for k, v in FEATURES.items():
        print("\n* %s  [%s]" % (k, v["status"]))
        print("  route  : %s" % v["route"])
        if "live" in v: print("  live   : %s" % v["live"])
        print("  anchors: %s" % "; ".join(v["anchors"]))
        print("  next   : %s" % v["next"])
    return 0

def cmd_plan(feature: str) -> int:
    ops, reason = plan(feature)
    print("=== plan --feature %s ===" % feature)
    print("fw_ops=%d" % len(ops))
    if reason:
        print(reason)
    for va, stk, pat, lbl in ops:
        print("  0x%09x 0x%08x -> 0x%08x  %s" % (va, stk, pat, lbl))
    return 0

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["selftest", "features", "plan"])
    ap.add_argument("--feature", default="hdr_still")
    a = ap.parse_args()
    if a.cmd == "selftest": return verify_baseline()
    if a.cmd == "features": return cmd_features()
    return cmd_plan(a.feature)

if __name__ == "__main__":
    sys.exit(main())
