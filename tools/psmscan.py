#!/usr/bin/env python3
"""psmscan.py -- psm 二进制静态扫描工具（ELF32 AArch64）

子命令:
  elf                解析 ELF 段表
  str VA|hex:OFF     dump 指定字符串
  settable           解析 settable 名表（0x7c5b8 起 NUL 分隔）
  list               解析 NET_DATA_SETTING_TYPE 指针表
  xref VA|hex:OFF    找 adrp+add 精确引用某地址的代码
  ctx VA|hex:OFF N   反汇编 N 条
"""
import sys, os, struct, glob

FIRMWARE_DIRS = [
    r'D:/DSH/work/magiclumix/22_设备文件系统_ROOTFS',
    r'D:/DSH/work/magiclumix/22_*',
]
PSM_GLOBS = [
    '根B_rootfs2/usr/pvc/bin/psm',
    '*B*/usr/pvc/bin/psm',
    '**/usr/pvc/bin/psm',
]

def find_psm():
    for d in FIRMWARE_DIRS:
        for g in PSM_GLOBS:
            hits = sorted(glob.glob(os.path.join(d, g), recursive=True))
            if hits:
                return hits[0]
    raise SystemExit('psm not found')

def load(path=None):
    path = path or find_psm()
    data = open(path, 'rb').read()
    return path, data

def elf_info(data):
    if data[:4] != b'\x7fELF':
        raise SystemExit('not ELF')
    is64 = data[4] == 2
    etype = struct.unpack_from('<H', data, 0x10)[0]
    entry = struct.unpack_from('<Q', data, 0x18)[0]
    phoff = struct.unpack_from('<Q', data, 0x20)[0]
    phnum = struct.unpack_from('<H', data, 0x38)[0]
    segs = []
    for i in range(phnum):
        t, fl, off, va, pa, fs, ms, al = struct.unpack_from('<IIQQQQQQ', data, phoff + i*56)
        segs.append(dict(type=t, flags=fl, off=off, va=va, filesz=fs, memsz=ms))
    return dict(is64=is64, etype=etype, entry=entry, segments=segs)

def v2o(segs, va):
    for s in segs:
        if s['type'] == 1 and s['va'] <= va < s['va'] + s['filesz']:
            return s['off'] + (va - s['va'])
    return None

def o2v(segs, off):
    for s in segs:
        if s['type'] == 1 and s['off'] <= off < s['off'] + s['filesz']:
            return s['va'] + (off - s['off'])
    return None

def cstr(data, off, n=96):
    e = data.find(b'\x00', off)
    if e < 0 or e - off > n:
        e = off + n
    return data[off:e].decode('latin1', 'replace')

def cmd_settable(data, segs):
    off = v2o(segs, 0x47c5b8)
    if off is None:
        off = 0x7c5b8
    names = []
    cur = []
    i = off
    while i < off + 0x600:
        c = data[i]
        if c == 0:
            if cur:
                names.append(''.join(cur)); cur = []
        elif 0x20 <= c < 0x7f:
            cur.append(chr(c))
        else:
            break
        i += 1
    print('settable count', len(names))
    for i, n in enumerate(names):
        print('%3d %s' % (i, n))
    return names

def cmd_list(data, segs):
    # 指针表基址 0x4928b8（若解析失败退回文件偏移）
    va = 0x4928b8
    off = v2o(segs, va) or (va - 0x400000)
    for k in range(120):
        p = struct.unpack_from('<Q', data, off + k*8)[0]
        o = v2o(segs, p)
        if o is None:
            print('# stop at', k, hex(p)); break
        print('%3d %s' % (k, cstr(data, o, 64)))

def cmd_xref(data, segs, target):
    segs_txt = [s for s in segs if s['type'] == 1 and s['flags'] & 4]
    hits = []
    for s in segs_txt:
        base = s['va']
        n = s['filesz'] // 4
        for i in range(n):
            w = struct.unpack_from('<I', data, s['off'] + i*4)[0]
            if (w & 0x9F000000) != 0x90000000:
                continue
            rd = w & 0x1f
            immlo = (w >> 29) & 3
            immhi = (w >> 5) & 0x7ffff
            imm = (immhi << 2) | immlo
            if imm & (1 << 20):
                imm -= 1 << 21
            va = base + i*4
            page = (va & ~0xfff) + (imm << 12)
            if page != (target & ~0xfff):
                continue
            for k in range(1, 8):
                if i + k >= n:
                    break
                w2 = struct.unpack_from('<I', data, s['off'] + (i+k)*4)[0]
                if (w2 & 0x7f800000) in (0x11000000, 0x51000000) and ((w2 >> 5) & 0x1f) == rd:
                    imm12 = (w2 >> 10) & 0xfff
                    if (w2 >> 22) & 1:
                        imm12 <<= 12
                    if page + imm12 == target:
                        hits.append((va, k))
                    break
    for va, k in hits:
        print(hex(va), 'delta_insn', k)
    print('total', len(hits))

def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    path, data = load(os.environ.get('PSM'))
    info = elf_info(data)
    segs = info['segments']
    cmd = a[0]
    if cmd == 'elf':
        print(path, len(data), 'entry', hex(info['entry']))
        for s in segs:
            print('type=%d flags=%d off=0x%x va=0x%x filesz=0x%x memsz=0x%x' % (
                s['type'], s['flags'], s['off'], s['va'], s['filesz'], s['memsz']))
    elif cmd == 'settable':
        cmd_settable(data, segs)
    elif cmd == 'list':
        cmd_list(data, segs)
    elif cmd == 'xref':
        t = int(a[1], 0)
        cmd_xref(data, segs, t)
    elif cmd == 'str':
        va = int(a[1], 0)
        o = v2o(segs, va)
        if o is None:
            o = va
        print(repr(cstr(data, o, 160)))
    else:
        print(__doc__)

if __name__ == '__main__':
    main()
