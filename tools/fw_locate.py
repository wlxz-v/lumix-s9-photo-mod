#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fw_locate.py — DC-S9 (MC8259 FW 0210) P05 / P06 / P09 固件分区自动定位器

只读查找设备所有者自备的 FW 0210 解包分区镜像（本项目不附带任何厂商固件）。
查找优先级：
  1. 环境变量 P05_PATH / P06_PATH / P09_PATH
  2. 本仓 firmware/ 目录
  3. 本仓 20_固件数据_FIRMWARE/ 目录（兼容旧布局）
  4. 同级 magiclumix/20_固件数据_FIRMWARE/ 或上级 firmware/ 目录
  5. 当前工作目录
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent

SPECS = {
    "p05": {
        "env": ("P05_PATH", "PART05_PATH"),
        "names": ("分区05_主程序_program.bin", "05_program.bin"),
        "keywords": ("program", "分区05", "partition05"),
        "size": 46_923_776,
        "md5": "a0f7e22fea6e7ac7aa0fd3cc191fb712",
    },
    "p06": {
        "env": ("P06_PATH", "P06_FILE", "PART06_PATH"),
        "names": (
            "分区06_压缩主程序LZ4解压_compress_pr_unpacked.bin",
            "06_compress_pr.unpacked.bin",
        ),
        "keywords": ("compress_pr_unpacked", "compress_pr.unpacked", "LZ4解压"),
        "size": 36_127_440,
        "md5": "048533a331de577fac2bbc2210198a17",
    },
    "p09": {
        "env": ("P09_PATH", "PART09_PATH"),
        "names": ("分区09_启动后3副本_postboot3_r.bin", "09_postboot3_r.bin"),
        "keywords": ("postboot3_r", "分区09", "partition09"),
        "size": 8_257_536,
        "md5": "2a328565b8102ccfefa020e430c4c928",
    },
}


def _search_dirs() -> list[Path]:
    dirs = [
        REPO_ROOT / "firmware",
        REPO_ROOT / "20_固件数据_FIRMWARE",
        REPO_ROOT,
        REPO_ROOT.parent / "magiclumix" / "20_固件数据_FIRMWARE",
        REPO_ROOT.parent / "lumix-s9-mod" / "firmware",
        REPO_ROOT.parent / "lumix-s9-mod" / "20_固件数据_FIRMWARE",
        REPO_ROOT.parent / "20_固件数据_FIRMWARE",
        REPO_ROOT.parent / "firmware",
        Path.cwd() / "firmware",
        Path.cwd(),
    ]
    seen = set()
    out = []
    for d in dirs:
        try:
            r = d.resolve()
        except OSError:
            continue
        if r not in seen and r.is_dir():
            seen.add(r)
            out.append(r)
    return out


def find_partition(kind: str) -> Optional[Path]:
    key = kind.lower()
    if key not in SPECS:
        raise ValueError(f"Unknown partition kind: {kind!r} (expected p05/p06/p09)")
    spec = SPECS[key]

    for env_k in spec["env"]:
        val = os.environ.get(env_k)
        if val and Path(val).is_file():
            return Path(val).resolve()

    dirs = _search_dirs()
    # 1) Exact known filename
    for d in dirs:
        for name in spec["names"]:
            cand = d / name
            if cand.is_file():
                return cand
    # 2) Keyword + exact size match
    for d in dirs:
        for f in sorted(d.glob("*.bin")):
            if f.stat().st_size == spec["size"]:
                return f
    # 3) Keyword match fallback
    for d in dirs:
        for f in sorted(d.glob("*.bin")):
            if any(kw.lower() in f.name.lower() for kw in spec["keywords"]):
                return f
    return None


def require_partition(kind: str) -> Path:
    p = find_partition(kind)
    if p is None:
        spec = SPECS[kind.lower()]
        raise FileNotFoundError(
            f"未找到 DC-S9 FW0210 {kind.upper()} 固件镜像（期望 {spec['names'][0]}，大小 {spec['size']} B，MD5 {spec['md5']}）。"
            f"请放入 firmware/ 目录或设置环境变量 {spec['env'][0]}。"
        )
    return p
