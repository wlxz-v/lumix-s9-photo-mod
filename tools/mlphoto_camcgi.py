
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mlphoto_camcgi.py — LUMIX cam.cgi 客户端：accctrl 三代握手 + capability/allmenu 抓取。
来源：sapoepsilon/lumix-remote docs/protocol-research.md（S5/S5IIX/G9II 实测整理）。

用法:
  python mlphoto_camcgi.py handshake  [--host IP] [--port 80] [--name NAME]
  python mlphoto_camcgi.py allmenu    [--host IP] [--port 80] [--out tmp/allmenu.xml]
  python mlphoto_camcgi.py capability [--host IP] [--port 80]
  python mlphoto_camcgi.py getstate   [--host IP] [--port 80]
  python mlphoto_camcgi.py raw "mode=getstate"
"""
import argparse, hashlib, os, re, sys, time, uuid as uuidlib
import urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# G9II 变体 B 的 9 个常量（Aikhjarto hash_wifi）
CONSTS = [892617780, 808663348, 808529965, 808529200, 942485552,
          758198320, 809579056, 842018864, 942748980]
C_LAST = 4281684038

SESSION = {"id": None}


def url(host, port, query):
    return "http://%s:%d/cam.cgi?%s" % (host, port, query)


def http_get(host, port, query, timeout=6, session=True):
    req = urllib.request.Request(url(host, port, query))
    if session and SESSION["id"]:
        req.add_header("X-SESSION_ID", SESSION["id"])
    req.add_header("User-Agent", "LUMIX Sync")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:
        return "ERR:%s" % e


def parse_result(xml):
    m = re.search(r"<result>(.*?)</result>", xml, re.S)
    return m.group(1).strip() if m else ""


def be32(n):
    return (n & 0xFFFFFFFF).to_bytes(4, "big")


def le32(n):
    return (n & 0xFFFFFFFF).to_bytes(4, "little")


def variant_b_value(nonce_hex):
    nonce = int.from_bytes(le32(int(nonce_hex, 16)), "big")
    out = b""
    for c in CONSTS:
        out += be32(nonce ^ c)
    return out.hex()


def variant_b_value2(nonce_hex):
    nonce = int.from_bytes(le32(int(nonce_hex, 16)), "big")
    return be32(nonce ^ C_LAST).hex()


def handshake(host, port, name, verbose=True):
    udid = str(uuidlib.uuid4())
    log = (lambda m: print("  " + m)) if verbose else (lambda m: None)

    # 1) legacy req_acc
    q = "mode=accctrl&type=req_acc&value=%s&value2=%s" % (udid, urllib.parse.quote(name))
    r = http_get(host, port, q, session=False)
    log("req_acc   -> %s" % r[:160])
    if "ok" in parse_result(r) and "err" not in parse_result(r):
        return ("req_acc", r)

    # 2) req_acc_a
    q = "mode=accctrl&type=req_acc_a&value=%s&value2=%s" % (udid, urllib.parse.quote(name))
    r = http_get(host, port, q, session=False)
    log("req_acc_a -> %s" % r[:160])
    if "ok" in parse_result(r) and "err" not in parse_result(r):
        return ("req_acc_a", r)

    # 3) req_acc_g -> nonce -> req_acc_e 轮询
    r = http_get(host, port, "mode=accctrl&type=req_acc_g", session=False)
    log("req_acc_g -> %s" % r[:160])
    m = re.search(r"ok,([0-9a-fA-F]{8})", r)
    if not m:
        return (None, r)
    nonce_hex = m.group(1)
    log("nonce = %s" % nonce_hex)

    uuid_hex = udid.replace("-", "")
    name_hex = name.encode().hex()
    attempts = [
        ("A(udn/name hex)", uuid_hex, name_hex),
        ("B(9const xor)", variant_b_value(nonce_hex), variant_b_value2(nonce_hex)),
        ("MD5", hashlib.md5(udid.encode()).hexdigest(), hashlib.md5(name.encode()).hexdigest()),
    ]
    for label, v1, v2 in attempts:
        for i in range(12):
            q = "mode=accctrl&type=req_acc_e&value=%s&value2=%s" % (v1, v2)
            r = http_get(host, port, q, session=False)
            res = parse_result(r)
            log("req_acc_e[%s#%d] -> %s" % (label, i, res[:80]))
            if res.startswith("ok"):
                if "err" in res or res == "ok_under_research_no_msg":
                    time.sleep(1.0)
                    continue
                parts = res.split(",")
                if len(parts) >= 5:
                    SESSION["id"] = parts[4]
                    return ("req_acc_e/" + label, r)
                if len(parts) >= 2 and len(parts[1]) >= 8 and re.fullmatch(r"[0-9a-fA-F]+", parts[1] or ""):
                    return ("req_acc_e(maybe session)", r)
                return ("req_acc_e/" + label, r)
            break
    return (None, r)


def save(out, text):
    p = out if os.path.isabs(out) else os.path.join(ROOT, out)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def main():
    ap = argparse.ArgumentParser(description="LUMIX cam.cgi 客户端（握手 + capability/allmenu）")
    ap.add_argument("--host", default="192.168.54.1")
    ap.add_argument("--port", type=int, default=80)
    ap.add_argument("--name", default="IrisCode")
    ap.add_argument("--out", default="tmp/allmenu.xml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("handshake", "allmenu", "capability", "getstate", "curmenu", "lens"):
        sub.add_parser(c)
    sub.add_parser("raw").add_argument("query")
    a = ap.parse_args()

    if a.cmd == "handshake":
        how, r = handshake(a.host, a.port, a.name)
        print("handshake:", how, "| session:", SESSION["id"])
        return 0 if how else 2

    print("[*] handshake ...")
    how, r = handshake(a.host, a.port, a.name)
    print("[*] handshake ->", how, "session:", SESSION["id"])
    if not how:
        print("[!] 握手失败，后续请求可能全被拒。相机是否在 Remote Shooting 模式？")

    if a.cmd == "raw":
        print(http_get(a.host, a.port, a.query))
    elif a.cmd == "allmenu":
        t = http_get(a.host, a.port, "mode=getinfo&type=allmenu", timeout=15)
        p = save(a.out, t)
        print("[+] allmenu %d bytes -> %s" % (len(t), p))
        for kw in ("4K_PHOTO", "6K", "HLG", "PHOTO_FORMAT", "RAW_BIT", "HDR", "MULTI_EXPO",
                   "LIVE_COMPOSITE", "BRACKET", "DRIVE_MODE", "PICTMODE"):
            hits = re.findall(r"[^\n<>]{0,60}%s[^\n<>]{0,60}" % kw, t, re.I)
            if hits:
                print("  [%s] %d hits: %s" % (kw, len(hits), hits[0][:120]))
    elif a.cmd == "capability":
        t = http_get(a.host, a.port, "mode=getinfo&type=capability", timeout=15)
        print(t[:4000])
        save("tmp/capability.xml", t)
    elif a.cmd == "curmenu":
        print(http_get(a.host, a.port, "mode=getinfo&type=curmenu", timeout=15)[:4000])
    elif a.cmd == "lens":
        print(http_get(a.host, a.port, "mode=getinfo&type=lens", timeout=10)[:2000])
    elif a.cmd == "getstate":
        print(http_get(a.host, a.port, "mode=getstate", timeout=8)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
