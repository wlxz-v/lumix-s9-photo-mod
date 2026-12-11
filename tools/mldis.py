#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# mldis.py -- shared ARM64 mini-disassembler for the S9 photo-mod static tools
import struct

def u32(d, o):
    return struct.unpack_from('<I', d, o)[0]

def u64(d, o):
    return struct.unpack_from('<Q', d, o)[0]

def sx(v, bits):
    if v & (1 << (bits - 1)):
        return v - (1 << bits)
    return v

def dec(w):
    # movz / movn / movk
    if (w & 0x7F800000) == 0x52800000:
        return ('movz_w', {'rd': w & 0x1F, 'val': ((w >> 5) & 0xFFFF) << (16 * ((w >> 21) & 3))})
    if (w & 0x7F800000) == 0x12800000:
        return ('movn_w', {'rd': w & 0x1F, 'val': (~(((w >> 5) & 0xFFFF) << (16 * ((w >> 21) & 3)))) & 0xFFFFFFFF})
    if (w & 0x7F800000) == 0x72800000:
        return ('movk_w', {'rd': w & 0x1F, 'val': (w >> 5) & 0xFFFF, 'hw': (w >> 21) & 3})
    # branches
    if (w & 0x7C000000) == 0x14000000:
        return ('b', {'delta': sx(w & 0x03FFFFFF, 26) * 4})
    if (w & 0x7C000000) == 0x94000000:
        return ('bl', {'delta': sx(w & 0x03FFFFFF, 26) * 4})
    if (w & 0xFF000010) == 0x54000000:
        return ('b.cond', {'delta': sx((w >> 5) & 0x7FFFF, 19) * 4, 'cond': w & 0xF})
    if (w & 0x7F000000) == 0x36000000:
        bit = ((w >> 19) & 0x1F) | ((w >> 26) & 0x20)
        return ('tbz', {'rt': w & 0x1F, 'bit': bit, 'delta': sx((w >> 5) & 0x3FFF, 14) * 4})
    if (w & 0x7F000000) == 0x37000000:
        bit = ((w >> 19) & 0x1F) | ((w >> 26) & 0x20)
        return ('tbnz', {'rt': w & 0x1F, 'bit': bit, 'delta': sx((w >> 5) & 0x3FFF, 14) * 4})
    if (w & 0xFFE0FC00) == 0xB4000000:
        return ('cbz', {'rt': w & 0x1F, 'delta': sx((w >> 5) & 0x7FFFF, 19) * 4})
    if (w & 0xFFE0FC00) == 0xB5000000:
        return ('cbnz', {'rt': w & 0x1F, 'delta': sx((w >> 5) & 0x7FFFF, 19) * 4})
    # adrp / add
    if (w & 0x9F000000) == 0x90000000:
        imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
        return ('adrp', {'rd': w & 0x1F, 'imm': sx(imm, 21) << 12})
    if (w & 0xFF800000) == 0x91000000:
        return ('add_x', {'rd': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'imm': (w >> 10) & 0xFFF})
    if (w & 0xFF800000) == 0x11000000:
        return ('add_w', {'rd': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'imm': (w >> 10) & 0xFFF})
    if (w & 0xFF800000) == 0x51000000:
        return ('sub_w', {'rd': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'imm': (w >> 10) & 0xFFF})
    # subs/cmp (immediate) / subs w
    if (w & 0xFF800000) == 0x71000000:
        return ('cmp_w_imm', {'rn': (w >> 5) & 0x1F, 'imm': (w >> 10) & 0xFFF})
    if (w & 0xFFE0FC00) == 0x6B000000:
        return ('cmp_w', {'rn': (w >> 5) & 0x1F, 'rm': (w >> 16) & 0x1F})
    if (w & 0xFFE0FC00) == 0x6A000000:
        return ('ands_w', {'rd': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'rm': (w >> 16) & 0x1F})
    if (w & 0xFFE00000) == 0x53000000:
        return ('lsr/lsl_w', {'rd': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'sh': (w >> 16) & 0x3F, 'type': (w >> 22) & 3})
    if (w & 0xFFE00000) == 0x2A000000:
        return ('orr_w', {'rd': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'rm': (w >> 16) & 0x1F})
    # loads / stores
    if (w & 0xFFC00000) == 0xB9000000:
        return ('str_w', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': ((w >> 10) & 0xFFF) * 4})
    if (w & 0xFFC00000) == 0x39000000:
        return ('strb', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': (w >> 10) & 0xFFF})
    if (w & 0xFFC00000) == 0x79000000:
        return ('strh', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': ((w >> 10) & 0xFFF) * 2})
    if (w & 0xFFC00000) == 0x39400000:
        return ('ldrb', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': (w >> 10) & 0xFFF})
    if (w & 0xFFC00000) == 0x79400000:
        return ('ldrh', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': ((w >> 10) & 0xFFF) * 2})
    if (w & 0xFFC00000) == 0xB9400000:
        return ('ldr_w', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': ((w >> 10) & 0xFFF) * 4})
    if (w & 0xFFC00000) == 0xF9400000:
        return ('ldr_x', {'rt': w & 0x1F, 'rn': (w >> 5) & 0x1F, 'off': ((w >> 10) & 0xFFF) * 8})
    return ('dcd', {'w': w})

def fmt(va, w):
    k, d = dec(w)
    if k in ('b', 'bl', 'b.cond', 'tbz', 'tbnz', 'cbz', 'cbnz'):
        tgt = va + d['delta']
        t = 'b.cond' if k == 'b.cond' else k
        cond = ''
        if k == 'b.cond':
            cond = ' #%d' % d['cond']
        return '%s 0x%x%s' % (t, tgt, cond)
    return k + ' ' + ', '.join('%s=%s' % (a, hex(b) if isinstance(b, int) and abs(b) > 9 else b) for a, b in d.items())

def disasm(data, base, va, count):
    out = []
    for i in range(count):
        off = va - base + i * 4
        if off < 0 or off + 4 > len(data):
            break
        w = u32(data, off)
        out.append((base + off, w, fmt(base + off, w)))
    return out
