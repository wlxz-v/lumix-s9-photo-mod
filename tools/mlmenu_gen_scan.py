#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# mlmenu_gen_scan.py -- 从 postboot 分区提取 psm 的菜单 XML 生成器片段，枚举全部可注入菜单项
# 依据：菜单 XML 不是静态文件，而是 psm 用 printf 格式串现场拼出来的（格式串在分区11 postboot5）
import sys, os, re, json, glob, argparse

FIRMWARE_DIRS = [
    r'D:/DSH/work/magiclumix/20_固件数据_FIRMWARE',
    r'D:/DSH/work/lumix-s9-mod/firmware',
    r'D:/DSH/work/lumix-s9-photo-mod/firmware',
]

def find_postboot():
    pats = [
        '分区11_启动后5副本_postboot5_r.bin',
        '*postboot5*.bin', '*postboot*.bin',
    ]
    for d in FIRMWARE_DIRS:
        if not os.path.isdir(d):
            continue
        for p in pats:
            hits = sorted(glob.glob(os.path.join(d, p)))
            if hits:
                return hits[0]
    return None

ID_RE = re.compile(rb'<item\s+id="menu_item_id_([^"]+)"')

def scan(path=None):
    path = path or find_postboot()
    if not path:
        raise SystemExit('postboot 分区未找到')
    d = open(path, 'rb').read()
    ids = []
    for m in ID_RE.finditer(d):
        ids.append(m.group(1).decode('ascii', 'replace'))
    # 去重保序
    seen = set(); uniq = []
    for i in ids:
        if i not in seen:
            seen.add(i); uniq.append(i)
    return {'path': path, 'size': len(d), 'items': len(ids), 'unique': len(uniq), 'ids': uniq}

def groups(ids):
    g = {}
    for i in ids:
        if i.startswith('ph_sty') or 'photostyle' in i: k = 'PhotoStyle/LUT'
        elif i.startswith('v_quality') or 'videoformat' in i: k = 'VideoQuality/Format'
        elif i.startswith('6k4k_photo') or '4kphoto' in i: k = '4K6KPhoto'
        elif i.startswith('raw_bit'): k = 'RawBit'
        elif i.startswith('bracket'): k = 'Bracket'
        elif i.startswith('hrs'): k = 'HRS'
        elif i.startswith('asprat'): k = 'Aspect'
        elif i.startswith('pictsize') or 'pictsize' in i: k = 'PictSize'
        elif i.startswith('quality'): k = 'Quality'
        else: k = 'Other'
        g.setdefault(k, []).append(i)
    return g

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=None)
    ap.add_argument('--json', default=None)
    ap.add_argument('--group', default=None)
    a = ap.parse_args()
    r = scan(a.file)
    if a.json:
        json.dump(r, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    g = groups(r['ids'])
    print('source:', r['path'])
    print('items:', r['items'], 'unique:', r['unique'])
    for k, v in g.items():
        print('---', k, len(v))
        if a.group and a.group != k:
            continue
        print('   ', ' '.join(v))
