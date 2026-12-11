#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""mlccdmo_read.py - TrackF 14-bit RAW 活体读取准备工具 (DC-S9 服务模式)

用途：在相机进入服务模式(COMx / HJ Shell)后，
  1) 扫 help 里 monitor/ccd/dump 类命令；
  2) 读 CCDMO 监视器描述符，尝试用 field3 指针定位 ccd_mon_out；
  3) 给定基址解码 sRawBitInfo(eStillSensorMode / 位深 / 压缩)；
  4) 对给定 RAM 区间做 ccd_mon_out 签名扫描。

复用手串口: 从 lumix-s9-mod/tools 载入 mlconsole(串口) 与 mlprores(dq/eq)。
只读操作，不发任何写命令（本脚本不含 eq 写入）。

用法:
  python mlccdmo_read.py ports
  python mlccdmo_read.py help                 # 过滤命令 + 存 tmp/console_help.txt
  python mlccdmo_read.py try-mon              # 试探 monitor/dump 类命令
  python mlccdmo_read.py desc                 # 读 CCDMO 描述符
  python mlccdmo_read.py follow               # 读描述符并用 field3 当指针解码
  python mlccdmo_read.py read 0x1e4b0000       # 解码给定基址的 ccd_mon_out
  python mlccdmo_read.py dump 0x11c84b7a0 64  # 通用十六进制 dump
  python mlccdmo_read.py scan 0x1e400000 0x200000   # 签名扫描区间
  python mlccdmo_read.py selftest              # 离线自检(无需相机)
"""
import argparse, os, re, struct, sys, time

DESC_VA = 0x11C84B7A0            # CCDMO 监视器描述符 (P06, 运行时 VA 与静态一致)
DESC_FN = 0x11C842DD0            # sprint(ccd_mon_out*, buf, sz, *len)
BITNAME = {0: "8BIT", 1: "10BIT", 2: "12BIT", 3: "14BIT", 4: "16BIT"}
DUMP_RE = re.compile(r"([0-9A-Fa-f]{16}):\s*([0-9A-Fa-f]{16})\s+([0-9A-Fa-f]{16})")

# monitor / dump 类候选命令（全部只读，安全试探）
MON_CMDS = ["mon", "monitor", "mon_list", "mondump", "monitor_dump", "ccdmon",
            "ccd_mon", "ccdmon_dump", "dump_mon", "mon_get", "moninfo",
            "mon_info", "dumpmon", "getmon", "mon help", "ccd help"]
HELP_FILTER = ("mon", "ccd", "dump", "dbg", "diag", "mem", "raw", "bit", "sensor", "sns", "isp")


def _find_tools():
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [here,
             os.path.join(here, "..", "..", "lumix-s9-mod", "tools"),
             os.path.join(here, "..", "..", "..", "lumix-s9-mod", "tools"),
             r"D:\DSH\work\lumix-s9-mod\tools"]
    env = os.environ.get("MLTOOLS")
    if env:
        cands.insert(0, env)
    for c in cands:
        if os.path.isfile(os.path.join(c, "mlconsole.py")):
            return os.path.abspath(c)
    return None


def _load():
    t = _find_tools()
    if not t:
        raise RuntimeError("mlconsole.py not found; set MLTOOLS=<path to lumix-s9-mod/tools>")
    if t not in sys.path:
        sys.path.insert(0, t)
    import mlconsole
    return mlconsole


def open_console(port, trace=False):
    mlconsole = _load()
    if not port:
        ports = mlconsole.list_ports()
        if not ports:
            raise RuntimeError("no COM port; camera not in console mode?")
        port = ports[0][0]
    c = mlconsole.Console(port, 115200, trace=trace)
    return c, port


def sync(c, n=2):
    """两次空行同步，吃掉上一条命令残留的读取（否则首字符会被吃）。"""
    for _ in range(n):
        c.write("\r")
        time.sleep(0.35)
        c.read(timeout=0.3, idle=0.15)


def cmd(c, text, wait=0.8):
    c.write(text + "\r")
    t0 = time.time()
    out = b""
    while time.time() - t0 < wait:
        ch = c.read(timeout=0.2, idle=0.1)
        if ch:
            out += ch
            if b"\n>" in out or out.rstrip().endswith(b">"):
                break
    return out.decode("utf-8", "replace")


def dq_bytes(c, addr, n):
    out = bytearray()
    for off in range(0, n, 16):
        r = cmd(c, "dq %x" % (addr + off), 0.7)
        m = DUMP_RE.search(r)
        if not m:
            raise RuntimeError("dq 0x%x failed: %r" % (addr + off, r))
        out += struct.pack("<QQ", int(m.group(2), 16), int(m.group(3), 16))
    return bytes(out[:n])


def w16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def w32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def decode_mon(b):
    """按 §2.2 偏移解码 ccd_mon_out。b 至少 0x38 字节。"""
    return {
        "bCcdrEnable": b[0x00],
        "unMonImageId": w16(b, 0x02),
        "bRawCaptured": b[0x0a],
        "bVrwCaptured": b[0x0b],
        "is_valid_raw_for_sh": b[0x0f],
        "eStillSensorMode": w32(b, 0x10),
        "eStillFinalOutputRawBitSize": w32(b, 0x14),
        "ePpmWriteBitSize": w32(b, 0x18),
        "ePpmWriteRawCompress": w32(b, 0x1c),
        "sPpmWriteYc.eFormat": w32(b, 0x20),
        "sPpmWriteYc.eBitSize": w32(b, 0x24),
        "sPpmWriteYc.eCompress": w32(b, 0x28),
        "sMovieYcInfo.eFormat": w32(b, 0x2c),
        "sMovieYcInfo.eBitSize": w32(b, 0x30),
        "sMovieYcInfo.eCompress": w32(b, 0x34),
    }


def fmt_mon(d):
    def bn(k):
        v = d[k]
        return "%d (%s)" % (v, BITNAME.get(v, "?")) if "BitSize" in k else str(v)
    lines = ["  %-30s = %s" % (k, bn(k) if "BitSize" in k else d[k]) for k in d]
    return "\n".join(lines)


def looks_like_mon(b, o):
    """签名判据(排除全零页): b[+0x00]∈{0,1}; +0x10∈[0,13]; +0x14,+0x18∈[1,4](10~16bit,非8bit);
    +0x1c∈[0,8]; +0x20∈[0,12]; 三个标志字节 ∈{0,1}."""
    try:
        if b[o] not in (0, 1):
            return False
        if b[o + 0x0a] not in (0, 1) or b[o + 0x0b] not in (0, 1) or b[o + 0x0f] not in (0, 1):
            return False
        if not (0 <= w32(b, o + 0x10) <= 13):
            return False
        if not (1 <= w32(b, o + 0x14) <= 4):
            return False
        if not (1 <= w32(b, o + 0x18) <= 4):
            return False
        if not (0 <= w32(b, o + 0x1c) <= 8):
            return False
        if not (0 <= w32(b, o + 0x20) <= 12):
            return False
        return True
    except Exception:
        return False


# ---------------- subcommands ----------------
def do_ports(_a):
    mlconsole = _load()
    ports = mlconsole.list_ports()
    if not ports:
        print("no COM ports registered (camera not in console mode)")
        return
    for name, desc in ports:
        print("%-8s %s" % (name, desc))


def do_help(a):
    c, port = open_console(a.port)
    try:
        sync(c)
        print("connected %s" % port)
        cmd(c, "", 0.4)
        out = cmd(c, "help", 1.5)
        os.makedirs("tmp", exist_ok=True)
        with open(os.path.join("tmp", "console_help.txt"), "w", encoding="utf-8") as f:
            f.write(out)
        print("full help -> tmp/console_help.txt (%d bytes)" % len(out))
        print("--- matched lines (monitor/ccd/dump/...) ---")
        hit = 0
        for ln in out.splitlines():
            low = ln.lower()
            if any(k in low for k in HELP_FILTER):
                print("  " + ln.rstrip())
                hit += 1
        print("(%d matched lines)" % hit)
    finally:
        c.close()


def do_try_mon(a):
    c, port = open_console(a.port)
    try:
        sync(c)
        print("connected %s ; probing %d monitor commands" % (port, len(MON_CMDS)))
        for cmdtxt in MON_CMDS:
            cmd(c, "", 0.3)
            r = cmd(c, cmdtxt, 0.7)
            body = r.strip().replace("\r", "")
            bad = ("invalid" in body.lower() or "unknown" in body.lower()
                   or "not found" in body.lower() or "error" in body.lower())
            flag = "INVALID" if bad else ("resp" if body else "empty")
            print("[%-7s] %-16s | %s" % (flag, cmdtxt, body[:160]))
    finally:
        c.close()


def do_desc(a):
    c, port = open_console(a.port)
    try:
        sync(c)
        b = dq_bytes(c, DESC_VA, 0x20)
        idv, fn, tagp, f3 = struct.unpack("<QQQQ", b)
        print("CCDMO desc @ 0x%x" % DESC_VA)
        print("  id      = 0x%x" % idv)
        print("  fn      = 0x%x  (expect 0x%x)" % (fn, DESC_FN))
        print("  tagptr  = 0x%x  (expect 0x11e0753f0 -> 'CCDMO')" % tagp)
        print("  field3  = 0x%x  (若运行时被写入=可能即 &ccd_mon_out)" % f3)
        print("  fn==expect: %s ; tag==expect: %s" % (fn == DESC_FN, tagp == 0x11E0753F0))
    finally:
        c.close()


def do_follow(a):
    c, port = open_console(a.port)
    try:
        sync(c)
        b = dq_bytes(c, DESC_VA, 0x20)
        idv, fn, tagp, f3 = struct.unpack("<QQQQ", b)
        print("CCDMO desc: id=0x%x fn=0x%x tag=0x%x field3=0x%x" % (idv, fn, tagp, f3))
        cand = []
        if 0x10F000000 <= f3 <= 0x120000000:
            cand.append(f3)
        # 也在描述符附近再看一格，防止布局错位
        for guess in [f3]:
            if guess and guess not in cand and 0x100000000 <= guess <= 0x130000000:
                cand.append(guess)
        if not cand:
            print("field3 不像指针。退路: 用 scan 在 RAM 里搜签名，或 try-mon 找监视器 dump 命令。")
            return
        for base in cand:
            print("\n--- try ccd_mon_out @ 0x%x ---" % base)
            try:
                sb = dq_bytes(c, base, 0x40)
                d = decode_mon(sb)
                print(fmt_mon(d))
                print("  signature_ok:", looks_like_mon(sb, 0))
            except Exception as e:
                print("  read failed:", e)
    finally:
        c.close()


def do_read(a):
    base = int(a.base, 0)
    c, port = open_console(a.port)
    try:
        sync(c)
        b = dq_bytes(c, base, 0x40)
        d = decode_mon(b)
        print("ccd_mon_out @ 0x%x" % base)
        print(fmt_mon(d))
        print("  signature_ok:", looks_like_mon(b, 0))
        print("  raw:", b.hex())
    finally:
        c.close()


def do_dump(a):
    base = int(a.base, 0)
    n = int(a.n, 0) if a.n else 64
    c, port = open_console(a.port)
    try:
        sync(c)
        b = dq_bytes(c, base, n)
        for off in range(0, len(b), 16):
            chunk = b[off:off + 16]
            q = chunk + b"\x00" * (16 - len(chunk))
            print("0x%016x  %016x %016x" % (base + off,
                                            struct.unpack("<Q", q[:8])[0],
                                            struct.unpack("<Q", q[8:16])[0]))
    finally:
        c.close()


def do_scan(a):
    base = int(a.base, 0)
    size = int(a.size, 0)
    c, port = open_console(a.port)
    try:
        sync(c)
        print("scan 0x%x .. 0x%x (%d bytes)" % (base, base + size, size))
        CHUNK = 0x2000
        found = []
        step = 8
        pos = base
        while pos < base + size:
            n = min(CHUNK, base + size - pos)
            try:
                buf = dq_bytes(c, pos, n)
            except Exception as e:
                print("  read fail @ 0x%x: %s" % (pos, e))
                pos += n
                continue
            o = 0
            while o + 0x38 <= len(buf):
                if looks_like_mon(buf, o):
                    found.append(pos + o)
                    print("  HIT 0x%x" % (pos + o))
                o += step
            pos += n
        print("total hits: %d" % len(found))
        for h in found[:20]:
            try:
                b = dq_bytes(c, h, 0x40)
                print("\n@ 0x%x" % h)
                print(fmt_mon(decode_mon(b)))
            except Exception as e:
                print("@ 0x%x decode fail: %s" % (h, e))
    finally:
        c.close()


def do_selftest(_a):
    # 造一个合法 ccd_mon_out 结构（12-bit / COMPRESSED_DNG 形态）
    b = bytearray(0x40)
    b[0x00] = 1                       # bCcdrEnable
    struct.pack_into("<H", b, 0x02, 7)
    b[0x0a] = 1
    struct.pack_into("<I", b, 0x10, 0)   # eStillSensorMode STILL_NORMAL
    struct.pack_into("<I", b, 0x14, 2)   # 12BIT
    struct.pack_into("<I", b, 0x18, 2)   # 12BIT
    struct.pack_into("<I", b, 0x1c, 4)   # COMPRESSED_DNG 型
    struct.pack_into("<I", b, 0x20, 0)
    d = decode_mon(b)
    assert d["eStillSensorMode"] == 0 and d["ePpmWriteBitSize"] == 2
    assert looks_like_mon(b, 0) is True
    # 把它放在偏移 0x100 处，确认扫描判据能在偏移上命中
    big = bytearray(0x200) + bytearray(0x40)
    big[0x100:0x140] = b
    assert looks_like_mon(big, 0x100) is True
    assert looks_like_mon(big, 0x0) is False
    # 破坏位深 -> 不应命中
    bad = bytearray(b)
    struct.pack_into("<I", bad, 0x18, 9)
    assert looks_like_mon(bad, 0) is False
    print("selftest PASS: decode_mon / looks_like_mon / offset scan")
    print(fmt_mon(d))


DRIVE_ENUM = {0: "DRIVE_DIAL_BURST", 2: "DRIVE_DIAL_SINGLE", 3: "DRIVE_DIAL_SELF",
              4: "DRIVE_DIAL_INTERVAL", 5: "DRIVE_DIAL_4K_PHOTO",
              6: "DRIVE_DIAL_POST_FOCUS", 7: "DRIVE_DIAL_BURST2",
              8: "DRIVE_DIAL_HIGHRESOSHOT"}

EVENT_CMDS = ["key", "key_event", "keyevent", "evt", "event", "post_event", "push",
              "post", "drive", "drivedial", "drive_dial", "set_drive", "set_drive_dial",
              "drv", "mode", "pictmode", "set_capture_param", "rec_mode_ctrl", "keydown"]


def do_keys(_a):
    print("Drive dial enum (value -> name)  [from P06 evm event table]:")
    for k in sorted(DRIVE_ENUM):
        print("  %d : %s" % (k, DRIVE_ENUM[k]))
    print("Key bit flags: KEY_4K_PHOTO=0x800000  KEY_TRIELMAR=0x400000 (KEY_* = key-event bitmasks)")


def do_try_event(a):
    c, port = open_console(a.port)
    try:
        sync(c)
        print("connected %s ; probing %d event/drive commands (no args -> usage, low risk)" % (port, len(EVENT_CMDS)))
        for cmdtxt in EVENT_CMDS:
            cmd(c, "", 0.3)
            r = cmd(c, cmdtxt, 0.7)
            body = r.strip().replace("\r", "")
            low = body.lower()
            bad = ("invalid" in low or "unknown" in low or "not found" in low or "no such" in low)
            flag = "INVALID" if bad else ("resp" if body else "empty")
            print("[%-7s] %-18s | %s" % (flag, cmdtxt, body[:160]))
    finally:
        c.close()


def main():
    ap = argparse.ArgumentParser(description="TrackF 14bit RAW live-read prep")
    ap.add_argument("--port", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ports", help="list COM ports").set_defaults(fn=do_ports)
    sub.add_parser("help", help="scan console help").set_defaults(fn=do_help)
    sub.add_parser("try-mon", help="probe monitor commands").set_defaults(fn=do_try_mon)
    sub.add_parser("desc", help="read CCDMO descriptor").set_defaults(fn=do_desc)
    sub.add_parser("follow", help="read desc + follow field3 ptr").set_defaults(fn=do_follow)
    pr = sub.add_parser("read", help="decode ccd_mon_out at base"); pr.add_argument("base"); pr.set_defaults(fn=do_read)
    pd = sub.add_parser("dump", help="hex dump"); pd.add_argument("base"); pd.add_argument("n", nargs="?"); pd.set_defaults(fn=do_dump)
    ps = sub.add_parser("scan", help="signature scan"); ps.add_argument("base"); ps.add_argument("size"); ps.set_defaults(fn=do_scan)
    sub.add_parser("keys", help="print drive-dial / key event map").set_defaults(fn=do_keys)
    sub.add_parser("try-event", help="probe event/key/drive console commands").set_defaults(fn=do_try_event)
    sub.add_parser("selftest", help="offline selftest").set_defaults(fn=do_selftest)

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
