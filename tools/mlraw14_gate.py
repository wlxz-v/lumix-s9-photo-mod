#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# mlraw14_gate.py -- 定位 RAW 位深 > 12bit 的门控，并把比较常量落到指令地址（补丁候选）
# 判据：IFD tag258 的值来自动态寄存器（+0x18/+0x14），但在写入前有一次 cmp wX,#3 (允许 8/10/12/14/16)
#      若把 cmp #3 改成 cmp #4 即可放行 14BIT，且下游 COMPRESSED_DNG 分支复用同一表（+4 / ePpmWriteRawCompress）
import sys, os, json, argparse
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import fw_locate, mldis

B06 = 0x11C336000
# 已确认的落点（docs/34 第 2 节）：IFD tag 派发表 + 公共尾部
TAG258_LANDING = 0x11C496380   # mov w22,#4 ; b 0x11c496250   (BitsPerSample 值 = 4)
TAG258_GATE    = 0x11C496210   # cmp w0,#3 ; b.ne 0x11c496464 (位深 >12BIT 的门控)
IFD_TAIL       = 0x11C496250

def pitch(va, count=14):
    d = fw_locate.find_partition('p06').read_bytes()
    return [{'va': hex(a), 'w': '%08x' % w, 'text': t} for a, w, t in mldis.disasm(d, B06, va, count)]

def candidates():
    return {
        'reach': {
            'site': hex(TAG258_GATE),
            'orig': '71000c1f  cmp w0,#3',
            'patch': '7100101f  cmp w0,#4',
            'meaning': '放行 14BIT(3)/16BIT(4) 进入 DNG 写出；不改位深本身，只解除封顶',
            'risk': '若 ISP 输出仍是 12bit，DNG 里会写 14 但数据 12 —— 必须与上游 eStillFinalOutputRawBitSize 同步改'
        },
        'value': {
            'site': hex(TAG258_LANDING),
            'orig': '52800080  mov w22,#4',
            'patch': '52800180  mov w22,#12  (与其它分支一致？需核) 或 528001c0 mov w22,#14',
            'meaning': '直接指定 DNG BitsPerSample 的取值',
            'risk': '硬编码值会盖住动态路径，仅用于验证写出链路是否被位深卡住'
        },
    }

def main():
    out = {'pitch': {}, 'candidates': candidates()}
    out['pitch']['gate'] = pitch(TAG258_GATE, 16)
    out['pitch']['landing'] = pitch(TAG258_LANDING - 0x18, 14)
    out['pitch']['tail'] = pitch(IFD_TAIL, 8)
    return out

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', nargs='?', default='all', choices=['all', 'pitch', 'selftest'])
    ap.add_argument('va', nargs='?', default=None)
    a = ap.parse_args()
    if a.cmd == 'selftest':
        assert mldis.dec(0x71000C1F)[0] == 'cmp_w_imm'
        print('selftest: gate decode OK')
        sys.exit(0)
    if a.cmd == 'pitch':
        va = int(a.va, 0)
        print(json.dumps(pitch(va, 20), indent=1))
        sys.exit(0)
    print(json.dumps(main(), indent=1))
