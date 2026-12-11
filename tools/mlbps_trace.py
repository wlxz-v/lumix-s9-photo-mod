#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mlbps_trace.py -- 从 BitsPerSample 的引用点反汇编 DNG 写出器，追位深取值来源

强判据：DNG 是 TIFF 结构，BitsPerSample 标签(id 258)的值即真位深。
  若有 mov wX,#14 并流入 tag 存储 -> 14-bit 写出通道存在；
  若只有 #12 且无 sRawBitInfo 动态路径 -> 写出侧封顶 12bit。

用法：python tools/mlbps_trace.py [all|ctx VA N|selftest]
"""
import sys, os, json, struct, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fw_locate

B06 = 0x11C336000
REFS = [0x11C377AE0, 0x11C3798CC]

def u32(d, o):
    return struct.unpack_from('<I', d, o)[0]

def dec(w):
    if (w & 0x7F800000) == 0x52800000:
        rd = w & 0x1F; imm = (w >> 5) & 0xFFFF; hw = (w >> 21) & 3
        return ('movz_w', {'rd': rd, 'val': imm << (16 * hw)})
    if (w & 0xFF800000) == 0x51000000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; imm = (w >> 10) & 0xFFF
        return ('sub_w_imm', {'rd': rd, 'rn': rn, 'imm': imm})
    if (w & 0xFF800000) == 0x11000000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; imm = (w >> 10) & 0xFFF
        return ('add_w_imm', {'rd': rd, 'rn': rn, 'imm': imm})
    if (w & 0xFFE00000) == 0xAA000000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; rm = (w >> 16) & 0x1F
        return ('orr_w_mov', {'rd': rd, 'rn': rn, 'rm': rm})
    if (w & 0xFFC00000) == 0xB9000000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = ((w >> 10) & 0xFFF) * 4
        return ('str_w', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFFC00000) == 0x39000000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = (w >> 10) & 0xFFF
        return ('strb', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFFC00000) == 0x79000000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = ((w >> 10) & 0xFFF) * 2
        return ('strh', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFC000000) == 0x94000000:
        imm = w & 0x03FFFFFF
        if imm & 0x02000000: imm -= 0x04000000
        return ('bl', {'delta': imm * 4})
    if (w & 0xFC000000) == 0x14000000:
        imm = w & 0x03FFFFFF
        if imm & 0x02000000: imm -= 0x04000000
        return ('b', {'delta': imm * 4})
    if (w & 0xFF000010) == 0x54000000:
        imm = (w >> 5) & 0x7FFFF
        if imm & 0x40000: imm -= 0x80000
        return ('b.cond', {'delta': imm * 4, 'cond': w & 0xF})
    if (w & 0x9F000000) == 0x90000000:
        rd = w & 0x1F; immlo = (w >> 29) & 3; immhi = (w >> 5) & 0x7FFFF
        imm = (immhi << 2) | immlo
        if imm & 0x100000: imm -= 0x200000
        return ('adrp', {'rd': rd, 'imm': imm << 12})
    if (w & 0xFF800000) == 0x91000000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; imm = (w >> 10) & 0xFFF
        return ('add_x_imm', {'rd': rd, 'rn': rn, 'imm': imm})
    if (w & 0xFFC00000) == 0xF9400000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = ((w >> 10) & 0xFFF) * 8
        return ('ldr_x', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFFC00000) == 0xB9400000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = ((w >> 10) & 0xFFF) * 4
        return ('ldr_w', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFFC00000) == 0x39400000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = (w >> 10) & 0xFFF
        return ('ldrb', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFFC00000) == 0x79400000:
        rt = w & 0x1F; rn = (w >> 5) & 0x1F; imm = ((w >> 10) & 0xFFF) * 2
        return ('ldrh', {'rt': rt, 'rn': rn, 'off': imm})
    if (w & 0xFFE0FC00) == 0x6B000000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; rm = (w >> 16) & 0x1F
        return ('subs_w', {'rd': rd, 'rn': rn, 'rm': rm})
    if (w & 0xFFE0FC00) == 0x71000000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; imm = (w >> 10) & 0xFFF
        return ('subs_w_imm', {'rd': rd, 'rn': rn, 'imm': imm})
    if (w & 0xFFE0FC00) == 0x1AC00000:
        rd = w & 0x1F; rn = (w >> 5) & 0x1F; rm = (w >> 16) & 0x1F
        return ('lslv_w', {'rd': rd, 'rn': rn, 'rm': rm})
    return ('dcd', {'w': w})

def dump(va, count=48, data=None, base=B06):
    d = data if data is not None else fw_locate.find_partition('p06').read_bytes()
    off = va - base
    rows = []
    for i in range(count):
        o = off + i * 4
        w = u32(d, o)
        k, det = dec(w)
        rows.append({'va': hex(va + i * 4), 'w': '%08x' % w, 'k': k, 'd': det})
    return rows

def trace():
    p06 = fw_locate.find_partition('p06').read_bytes()
    out = []
    for ref in REFS:
        start = ref
        for k in range(1, 400):
            w = u32(p06, (ref - k * 4) - B06)
            if w == 0xA9BF7BFD or (w & 0xFFC07FFF) == 0xA9807BFD or (w & 0xFF8003FF) == 0xA9007BFD:
                start = ref - k * 4
                break
        rows = dump(start, 460, p06)
        consts = [r for r in rows if r['k'] == 'movz_w' and r['d'].get('val') in (14, 12, 0x0C, 0x0E, 3, 4, 2, 10, 16)]
        stores = [r for r in rows if r['k'] in ('str_w', 'strh', 'strb')]
        out.append({'ref': hex(ref), 'func_start': hex(start),
                    'consts': consts[:40], 'stores_count': len(stores),
                    'stores_sample': stores[:20]})
    return out

def selftest():
    assert dec(0x528001C0)[0] == 'movz_w' and dec(0x528001C0)[1]['val'] == 14
    assert dec(0x52800180)[1]['val'] == 12
    assert dec(0xB9001C14)[0] == 'str_w'
    print('selftest: decoders OK')
    return 0

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', nargs='?', default='all', choices=['all', 'ctx', 'selftest'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    if a.cmd == 'selftest':
        sys.exit(selftest())
    if a.cmd == 'ctx':
        va = int(a.args[0], 0)
        n = int(a.args[1], 0) if len(a.args) > 1 else 48
        for r in dump(va, n):
            print(r['va'], r['w'], r['k'], r['d'])
        sys.exit(0)
    r = trace()
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(r, f, ensure_ascii=False, indent=1)
    print(json.dumps(r, ensure_ascii=False, indent=1)[:9000])
