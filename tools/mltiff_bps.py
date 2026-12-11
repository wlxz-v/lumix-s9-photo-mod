#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mltiff_bps.py -- 在 P06 里定位 TIFF/DNG 标签写入口，判定 BitsPerSample(258) 的写入者

思路：DNG 写出器不直接用字符串常量，而是把 tag id 当整数写进 IFD。
  扫 P06：找 movz wX,#258 (0x102) 的常量出现点 -> 反汇编上下文 -> 看是否流入 tag 写入。
  同时找 0x0102 的 16-bit 字面量（.data 静态 IFD 模板）作为旁证。

用法：python tools/mltiff_bps.py [scan|ctx VA N|selftest]
"""
import sys, os, json, struct, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fw_locate
from mlbps_trace import dec, u32

B06 = 0x11C336000
TAG_BPS = 258       # 0x102
TAG_SAMPLES = 277   # 0x115
TAG_COMPRESSION = 259
TAG_BITSPERSAMPLE_ALT = 0x0102

def scan_movz_const(val, part='p06'):
    base = B06
    d = fw_locate.find_partition(part).read_bytes()
    hits = []
    n = len(d) & ~3
    for off in range(0, n, 4):
        w = u32(d, off)
        k, det = dec(w)
        if k == 'movz_w' and det.get('val') == val:
            hits.append(base + off)
    return hits

def context(va, before=10, after=26):
    d = fw_locate.find_partition('p06').read_bytes()
    off = va - B06
    rows = []
    for k in range(-before, after + 1):
        o = off + k * 4
        w = u32(d, o)
        kind, det = dec(w)
        rows.append({'va': hex(B06 + o), 'w': '%08x' % w, 'k': kind, 'd': det})
    return rows

def main(cmd='scan', args=()):
    out = {}
    for name, val in (('BitsPerSample', TAG_BPS), ('Compression', TAG_COMPRESSION),
                      ('SamplesPerPixel', TAG_SAMPLES)):
        hits = scan_movz_const(val)
        out[name] = {'value': val, 'count': len(hits), 'vas': [hex(h) for h in hits[:24]]}
    # 扩展：找 0x0102 的 16bit 静态模板
    d = fw_locate.find_partition('p06').read_bytes()
    tpl = []
    needle = struct.pack('<HH', 0x0102, 3)
    i = 0
    while True:
        i = d.find(needle, i)
        if i < 0: break
        tpl.append(hex(B06 + i)); i += 1
        if len(tpl) >= 24: break
    out['static_ifd_templates'] = tpl
    return out

def selftest():
    assert dec(0x52802040)[1]['val'] == 258, dec(0x52802040)
    print('selftest: movz #258 decode OK')
    return 0

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', nargs='?', default='scan', choices=['scan', 'ctx', 'selftest'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    if a.cmd == 'selftest':
        sys.exit(selftest())
    if a.cmd == 'ctx':
        va = int(a.args[0], 0); n = int(a.args[1], 0) if len(a.args) > 1 else 26
        for r in context(va, n, n):
            print(r['va'], r['w'], r['k'], r['d'])
        sys.exit(0)
    r = main()
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    print(json.dumps(r, ensure_ascii=False, indent=1)[:6000])
