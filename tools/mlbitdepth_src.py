#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mlbitdepth_src.py -- 判定 DNG/TIFF BitsPerSample(tag 258) 的取值是常量还是动态

判据：在 tag-258 写入函数的函数体范围内，看 tag value 寄存器(sNorm)最终来自
  - movz 常量 12/14  -> 硬编码（若只有 12，则写出侧封顶 12bit）
  - ldrb/ldrh from ctx（如 +0x14/+0x18 的 BitSize）-> 动态，14bit 只需让上游字段=3

用法：python tools/mlbitdepth_src.py [find-backend|body|selftest]
"""
import sys, os, json, struct, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fw_locate
from mlbps_trace import dec, u32

B06 = 0x11C336000
IFD_TAGS = [256, 257, 258, 259, 260, 261, 264, 265, 277, 278, 279, 280, 281, 284, 312, 313, 33434, 34853, 33437, 37386]

def find_ifd_tables():
    """找 movz #tag ; b <common> 的连续序列起始（IFD 标签派发表）"""
    d = fw_locate.find_partition('p06').read_bytes()
    seqs = []
    n = len(d) & ~3
    run = []
    for off in range(0, n, 4):
        w = u32(d, off)
        k, det = dec(w)
        if k == 'movz_w' and det.get('val') in IFD_TAGS and det.get('rd') == 0:
            nxt = u32(d, off + 8) if off + 8 < n else 0
            if (nxt & 0xFC000000) == 0x14000000:  # b <common>
                run.append(B06 + off)
        else:
            if len(run) >= 6:
                seqs.append({'start': hex(run[0]), 'end': hex(run[-1]), 'count': len(run)})
            run = []
    if len(run) >= 6:
        seqs.append({'start': hex(run[0]), 'end': hex(run[-1]), 'count': len(run)})
    return seqs

def find_common_backend(seq_start_va, span=0x400):
    """从派发表里每条 b 的目标中找出共同汇聚点"""
    d = fw_locate.find_partition('p06').read_bytes()
    from collections import Counter
    c = Counter()
    for va in range(seq_start_va, seq_start_va + span, 8):
        off = va - B06
        if off + 8 > len(d): break
        nxt = u32(d, off + 4)
        k, det = dec(nxt)
        if k == 'b':
            c[va + 4 + det['delta']] += 1
    return [(hex(t), n) for t, n in c.most_common(6)]

def scan_dynamic_bitsize(d, base, lo, hi):
    """扫 ldrb/ldrh from [xN,#0x14]/[#0x18] —— BitSize 字段读取点"""
    out = []
    for off in range(lo - base, hi - base, 4):
        w = u32(d, off)
        k, det = dec(w)
        if k in ('ldrb', 'ldrh') and det.get('off') in (0x14, 0x18):
            out.append({'va': hex(base + off), 'k': k, 'rt': det['rt'], 'rn': det['rn'], 'off': det['off']})
    return out

def selftest():
    print('selftest: imports OK')
    return 0

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', nargs='?', default='find-backend', choices=['find-backend', 'body', 'selftest'])
    ap.add_argument('args', nargs='*')
    a = ap.parse_args()
    if a.cmd == 'selftest':
        sys.exit(selftest())
    d = fw_locate.find_partition('p06').read_bytes()
    if a.cmd == 'find-backend':
        seqs = find_ifd_tables()
        print('IFD dispatch tables:', json.dumps(seqs[:8], indent=1))
        for s in seqs[:4]:
            st = int(s['start'], 16)
            print(s['start'], '->', find_common_backend(st, int(s['count']) * 8 + 64))
        sys.exit(0)
    if a.cmd == 'body':
        if not a.args:
            print('需要参数：起始VA 长度'); sys.exit(1)
        va = int(a.args[0], 0); ln = int(a.args[1], 0)
        hits = scan_dynamic_bitsize(d, B06, va, va + ln)
        print(json.dumps(hits, indent=1))
        sys.exit(0)
