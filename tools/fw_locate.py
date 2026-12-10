#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fw_locate.py — DC-S9 (MC8259 FW 0210) P05 / P06 / P09 固件分区自动定位器

只读查找设备所有者自备的 FW 0210 解包分区镜像（本项目不附带任何厂商固件）。
查找优先级：
  1. 环境变量 P05_PATH / P06_PATH / P09_PATH
  2. 本仓 firmware/ 目录
  3. 本仓 20_固件数据_FIRMWARE/ 目录（兼容旧布局）
  4. 同级 magiclumix/20_固件数据_FIRMWARE/
  5. 同级 lumix-s9-mod/firmware/ 或 lumix-s9-mod/20_固件数据_FIRMWARE/
  6. 上级 firmware/ 目录
  7. 当前工作目录
"""
from __future__ import annotations

import hashlib
import os
import sys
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
    for d in dirs:
        for name in spec["names"]:
            cand = d / name
            if cand.is_file():
                return cand

    for d in dirs:
        for f in sorted(d.glob("*.bin")):
            try:
                if f.stat().st_size == spec["size"]:
                    return f
            except OSError:
                continue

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
            f"未找到 DC-S9 FW0210 {kind.upper()} 固件镜像"
            f"（期望 {spec['names'][0]}，大小 {spec['size']} B，MD5 {spec['md5']}）。"
            f"请放入 firmware/ 目录或设置环境变量 {spec['env'][0]}。"
        )
    return p


def verify_partition(kind: str, check_md5: bool = True) -> dict:
    """返回 {path, size, expected_size, size_ok, md5, expected_md5, md5_ok}。"""
    p = require_partition(kind)
    spec = SPECS[kind.lower()]
    size = p.stat().st_size
    result = {
        "kind": kind.lower(),
        "path": str(p),
        "size": size,
        "expected_size": spec["size"],
        "size_ok": size == spec["size"],
        "md5": None,
        "expected_md5": spec["md5"],
        "md5_ok": None,
    }
    if check_md5:
        h = hashlib.md5()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        result["md5"] = h.hexdigest()
        result["md5_ok"] = result["md5"] == spec["md5"]
    return result


def main(argv: list[str]) -> int:
    check_md5 = "--no-md5" not in argv
    print("=== fw_locate · DC-S9 FW0210 分区定位 ===")
    print(f"项目根: {REPO_ROOT}")
    print(f"搜索目录 ({len(_search_dirs())}):")
    for d in _search_dirs():
        print(f"  - {d}")
    print()
    ok = 0
    for kind in ("p05", "p06", "p09"):
        try:
            info = verify_partition(kind, check_md5=check_md5)
        except FileNotFoundError as exc:
            print(f"[MISS] {kind.upper()}: {exc}")
            continue
        mark = "OK  " if info["size_ok"] else "SIZE"
        if check_md5 and not info["md5_ok"]:
            mark = "MD5!"
        else:
            ok += 1
        print(f"[{mark}] {kind.upper()}  {info['size']:>10,} B  {info['path']}")
        if check_md5:
            print(f"        md5 {info['md5']}  (期望 {info['expected_md5']})")
    print()
    print(f"结论: {ok}/3 分区校验通过（{'含' if check_md5 else '不含'} MD5）")
    return 0 if ok == 3 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
