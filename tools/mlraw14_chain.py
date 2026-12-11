#!/usr/bin/env python3
"""mlraw14_chain.py -- 14bit RAW 三个分区 TIFF 写入链对齐核查

检查：
 A. P06 IFD 派发表（0x11C498C00 一带）的 tag 258 条目
 B. P05 另一套 TIFF 写入器（0x10F986F80 一带）
 C. P09 的 movz #256 条目
 D. 三处的 BitsPerSample 取值来源是否同一门控

输出：对齐表 + 风险点
"""
import sys, os, struct, glob, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mldis import disasm

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW = r'D:/DSH/work/magiclumix/20_固件数据_FIRMWARE'
PARTS = {
    'P05': (0x10F925E00, ['*05*.bin']),
    'P06': (0x11C336000, ['*06*unpacked*.bin']),
    'P09': (0x11ECF6000, ['*09*.bin']),
}

def find(kind):
    base, pats = PARTS[kind]
    for pat in pats:
        hits = sorted(glob.glob(os.path.join(FW, pat)))
        hits = [h for h in hits if 'unpacked' in h] or hits
        if hits:
            return hits[0], open(hits[0], 'rb').read(), base
    raise SystemExit(kind + ' not found')

def scan_movz_branch(data, base, tag, window=2):
    """找 <movz w0,#tag> 后接 b/bl 的模式（IFD 派发表）。"""
    out = []
    n = len(data)//4
    for i in range(n):
        w = struct.unpack_from('<I', data, i*4)[0]
        if (w & 0xFF800000) != 0x52800000:
            continue
        rd = w & 0x1f
        imm = (w >> 5) & 0xffff
        if imm != tag:
            continue
        for k in range(1, window+1):
            if i+k >= n:
                break
            w2 = struct.unpack_from('<I', data, i+k)[0]
            if (w2 & 0xFC000000) == 0x14000000:  # b
                imm26 = w2 & 0x3ffffff
                if imm26 & (1 << 25):
                    imm26 -= 1 << 26
                tgt = base + (i+k)*4 + (imm26 << 2)
                out.append(dict(va=base+i*4, kind='b', target=tgt, rd=rd))
                break
            if (w2 & 0xFC000000) == 0x94000000:  # bl
                imm26 = w2 & 0x3ffffff
                if imm26 & (1 << 25):
                    imm26 -= 1 << 26
                tgt = base + (i+k)*4 + (imm26 << 2)
                out.append(dict(va=base+i*4, kind='bl', target=tgt, rd=rd))
                break
    return out

def main():
    report = {}
    for kind in ('P05', 'P06', 'P09'):
        path, data, base = find(kind)
        entry = dict(path=path, size=len(data), base=hex(base))
        for tag in (256, 257, 258, 259, 273, 277, 279):
            hits = scan_movz_branch(data, base, tag)
            entry['tag_%d' % tag] = dict(count=len(hits),
                                         sites=[hex(h['va']) for h in hits[:12]],
                                         targets=sorted(set(hex(h['target']) for h in hits[:12])))
        report[kind] = entry
        print('===', kind, path, len(data), hex(base))
        for tag in (256, 257, 258, 259, 277):
            e = entry['tag_%d' % tag]
            print('  tag %3d: %2d sites %s' % (tag, e['count'], e['sites'][:6]))
            if e['targets']:
                print('           -> %s' % e['targets'][:6])
    os.makedirs(os.path.join(REPO, 'tmp'), exist_ok=True)
    json.dump(report, open(os.path.join(REPO, 'tmp', 'tiff_chain_align.json'), 'w'), indent=1)
    print('saved tmp/tiff_chain_align.json')

if __name__ == '__main__':
    main()
