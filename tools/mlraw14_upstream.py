#!/usr/bin/env python3
"""mlraw14_upstream.py -- 14-bit RAW 上游决策静态追踪

目标：找到是谁把 ccd_mon_out.sRawBitInfo.eStillFinalOutputRawBitSize 写成 2(12BIT) 而不是 3(14BIT)。

手法：
1. 扫 P06 全分区，找 strb/strh/str w,[xN,#0x14] 且基址寄存器来自某处 ldr xN,[..] 的模式
2. 对每个候选，回溯前 40 条指令找 cmp #2/#3 或 movz #2 / #3 常量
3. 输出候选函数起点 + 常量 + 上下文

子命令:
  scan [--min-off 0x10] [--max-off 0x2c]
  ctx VA [n]
  callers VA        找 bl 调用某函数的位置
"""
import sys, os, struct, glob, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mldis import disasm

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW_DIRS = [
    r'D:/DSH/work/magiclumix/20_固件数据_FIRMWARE',
    os.path.join(REPO, 'firmware'),
]
P06_GLOBS = ['*06*unpacked*.bin']
PART_BASE = {'P05': 0x10F925E00, 'P06': 0x11C336000, 'P09': 0x11ECF6000}

def find_part(kind='P06'):
    for d in FW_DIRS:
        if not os.path.isdir(d):
            continue
        for g in P06_GLOBS:
            hits = sorted(glob.glob(os.path.join(d, g)))
            hits = [h for h in hits if 'unpacked' in h] or hits
            if hits:
                return hits[0]
    raise SystemExit('%s not found' % kind)

def load(kind='P06'):
    path = find_part(kind)
    data = open(path, 'rb').read()
    return path, data, PART_BASE[kind]

def scan_offsets(data, base, offsets):
    hits = []
    n = len(data) // 4
    for i in range(n):
        w = struct.unpack_from('<I', data, i*4)[0]
        op = w & 0xFFC00000
        if op in (0x39000000, 0x79000000, 0xB9000000):
            rn = (w >> 5) & 0x1f
            imm12 = (w >> 10) & 0xfff
            size = (w >> 30) & 3
            rt = w & 0x1f
            for off in offsets:
                if imm12 * (1 << size) == off:
                    hits.append(dict(va=base + i*4, off=off, rn=rn, rt=rt, size=size,
                                     kind={0: 'strb', 1: 'strh', 2: 'str', 3: 'str'}[size]))
    return hits

def cmd_scan(offsets):
    path, data, base = load('P06')
    print('P06', path, len(data), hex(base))
    hits = scan_offsets(data, base, offsets)
    print('write sites:', len(hits))
    by_off = {}
    for h in hits:
        by_off.setdefault(h['off'], []).append(h)
    for off in sorted(by_off):
        print('--- offset 0x%x : %d sites' % (off, len(by_off[off])))
    os.makedirs(os.path.join(REPO, 'tmp'), exist_ok=True)
    json.dump(hits, open(os.path.join(REPO, 'tmp', 'raw14_write_sites.json'), 'w'), indent=1)
    return hits

def cmd_ctx(va, n=60):
    path, data, base = load('P06')
    for v, w, t in disasm(data, base, va, n):
        print(hex(v), t)

def cmd_callers(target):
    path, data, base = load('P06')
    hits = []
    n = len(data)//4
    for i in range(n):
        w = struct.unpack_from('<I', data, i*4)[0]
        if (w & 0xFC000000) != 0x94000000:
            continue
        imm = w & 0x3ffffff
        if imm & (1 << 25):
            imm -= 1 << 26
        tgt = base + i*4 + (imm << 2)
        if tgt == target:
            hits.append(base + i*4)
    print('callers of', hex(target), len(hits))
    for h in hits:
        print(' ', hex(h))

def cmd_offsets_hits(off):
    path, data, base = load('P06')
    hits = scan_offsets(data, base, [off])
    for h in hits:
        print(hex(h['va']), h['kind'], 'x%d' % h['rn'], 'w%d' % h['rt'])

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] == 'scan':
        cmd_scan([0x10, 0x14, 0x18, 0x1c, 0x20, 0x24, 0x28])
    elif a[0] == 'ctx':
        cmd_ctx(int(a[1], 0), int(a[2]) if len(a) > 2 else 60)
    elif a[0] == 'callers':
        cmd_callers(int(a[1], 0))
    elif a[0] == 'hits':
        cmd_offsets_hits(int(a[1], 0))
    else:
        print(__doc__)
