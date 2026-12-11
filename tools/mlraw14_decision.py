#!/usr/bin/env python3
"""mlraw14_decision.py -- 定位 14-bit RAW 的上游决策点（选取 eStillSensorMode / RawBitSize 的函数）

证据链：
1. ccd_mon_out.sRawBitInfo 字段串在 P06 0x11E0755FB 区，dump 函数 = 0x11C842DD0
2. 字段偏移：eStillSensorMode +0x10 / eStillFinalOutputRawBitSize +0x14 /
   ePpmWriteBitSize +0x18 / ePpmWriteRawCompress +0x1c
3. SensorMode 枚举串 STILL_NORMAL / STILL_VPIX_SHORT ... 在 0x11E075000 页前段
4. 本工具扫 P06 中「向 +0x10 写枚举值」与「读取 +0x10 后选 +0x14」的位置

子命令：
  enum            打印 SensorMode 枚举表（串 + 邻近 movz 立即数）
  sensor-writes   所有写 +0x10 的位置（带前置常量）
  bitdecide       读 +0x10 且在 +0x14 写 2/3 的候选
  ctx VA [n]
"""
import sys, os, struct, glob, re, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mldis import disasm

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW = r'D:/DSH/work/magiclumix/20_固件数据_FIRMWARE'
P06_BASE = 0x11C336000
P06_PATH_GLOB = '*06*unpacked*.bin'

def load():
    hits = sorted(glob.glob(os.path.join(FW, P06_PATH_GLOB)))
    if not hits:
        raise SystemExit('P06 not found')
    return hits[0], open(hits[0], 'rb').read(), P06_BASE

def cmd_enum():
    path, data, base = load()
    off = 0x11E075000 - base
    seg = data[off:off + 0x1000]
    names = []
    i = 0
    while i < len(seg):
        if 0x41 <= seg[i] <= 0x5a:
            j = i
            while j < len(seg) and (0x41 <= seg[j] <= 0x5a or seg[j] == 0x5f or 0x30 <= seg[j] <= 0x39):
                j += 1
            s = seg[i:j].decode('latin1')
            if len(s) >= 3 and s not in names:
                names.append(s)
            i = j
        else:
            i += 1
    # 只保留 SensorMode / 其它明显枚举
    keep = [n for n in names if n.isupper() or '_' in n]
    print('enum-like strings', len(keep))
    for n in keep[:80]:
        print(' ', n)
    # 打印该页内所有指针表（qword 指向本页）
    print('--- pointer table entries pointing into this page ---')
    found = []
    raw = struct.pack('<Q', 0x11E075000)
    for m in re.finditer(re.escape(raw[:5]), data):
        i = m.start()
        q = struct.unpack_from('<Q', data, i)[0]
        if 0x11E075000 <= q < 0x11E076000:
            found.append((base + i, q))
    for f in found[:40]:
        print(' ', hex(f[0]), hex(f[1]), repr(data[f[1]-base:f[1]-base+32].split(b'\x00')[0].decode('latin1')))

def cmd_sensor_writes():
    path, data, base = load()
    n = len(data)//4
    res = []
    for i in range(n):
        w = struct.unpack_from('<I', data, i*4)[0]
        if (w & 0xFFC00000) != 0xB9000000:
            continue
        if ((w >> 10) & 0xfff) != 0x10:
            continue
        rn = (w >> 5) & 0x1f
        rt = w & 0x1f
        # 往前 8 条找 mov 立即数
        const = None
        for k in range(1, 9):
            w2 = struct.unpack_from('<I', data, (i-k)*4)[0]
            if (w2 & 0xFF800000) == 0x52800000 and (w2 & 0x1f) == rt:
                const = (w2 >> 5) & 0xffff
                break
        res.append((base + i*4, rn, rt, const))
    print('str +0x10 sites', len(res))
    for r in res[:60]:
        print(' ', hex(r[0]), 'x%d' % r[1], 'w%d' % r[2], 'const=%s' % (hex(r[3]) if r[3] is not None else '-'))
    json.dump([dict(va=hex(r[0]), rn=r[1], rt=r[2], const=r[3]) for r in res],
              open(os.path.join(REPO, 'tmp', 'sensor_writes.json'), 'w'), indent=1)

def cmd_ctx(va, n=60):
    path, data, base = load()
    for v, w, t in disasm(data, base, va, n):
        print(hex(v), t)

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] == 'enum':
        cmd_enum()
    elif a[0] == 'sensor-writes':
        cmd_sensor_writes()
    elif a[0] == 'ctx':
        cmd_ctx(int(a[1], 0), int(a[2]) if len(a) > 2 else 60)
    else:
        print(__doc__)
