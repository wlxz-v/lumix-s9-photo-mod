
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mlphoto_hunt.py — 守望相机 psm 服务窗口；命中即刻抓 API 指纹(只读)并存档。
用法: python mlphoto_hunt.py [IP] [秒数] [--fire]
"""
import socket, time, datetime, sys, os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
FIRE = "--fire" in sys.argv
IP   = ARGS[0] if len(ARGS) > 0 else "192.168.54.1"
DUR  = int(ARGS[1]) if len(ARGS) > 1 else 900
PORTS = (80, 50001)
LOG  = os.path.join(ROOT, "tmp", "hunt.log")
os.makedirs(os.path.dirname(LOG), exist_ok=True)


def ts():
    return datetime.datetime.now().strftime("%H:%M:%S")


def log(m):
    line = "[%s] %s" % (ts(), m)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def is_open(port, timeout=0.5):
    s = socket.socket(); s.settimeout(timeout)
    try:
        s.connect((IP, port)); return True
    except Exception:
        return False
    finally:
        s.close()


def http_get(port, path, timeout=5):
    req = "GET %s HTTP/1.1\r\nHost: %s:%d\r\nConnection: close\r\n\r\n" % (path, IP, port)
    s = socket.socket(); s.settimeout(timeout)
    try:
        s.connect((IP, port)); s.sendall(req.encode())
        buf = b""
        while len(buf) < 65536:
            d = s.recv(4096)
            if not d: break
            buf += d
        return buf
    except Exception as e:
        return ("ERR:%s" % type(e).__name__).encode()
    finally:
        s.close()


PATHS = [
    "/cam.cgi?mode=getinfo",
    "/cam.cgi?mode=getstate",
    "/cam.cgi?mode=getsetting&type=all",
    "/cam.cgi?mode=camcmd&value=recmode",
    "/remote/get-state",
    "/remote/get-setting",
    "/",
]


def call_inject(args):
    cmd = [sys.executable, "-X", "utf8", os.path.join(ROOT, "tools", "mlphoto_inject.py")] + args
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        out = (r.stdout or "") + (r.stderr or "")
        return out.strip()[:1200]
    except Exception as e:
        return "SUBPROC_ERR:%s" % type(e).__name__


def call_camcgi(args):
    cmd = [sys.executable, "-X", "utf8", os.path.join(ROOT, "tools", "mlphoto_camcgi.py")] + args
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        return ((r.stdout or "") + (r.stderr or "")).strip()[:2500]
    except Exception as e:
        return "SUBPROC_ERR:%s" % type(e).__name__


def fingerprint(port):
    log("---- fingerprint port %d (read-only) ----" % port)
    for p in PATHS:
        r = http_get(port, p)
        head = r.split(b"\r\n\r\n", 1)
        body = head[1] if len(head) > 1 else r
        log("GET %-42s -> %d bytes | %s" % (p, len(r), body[:300].decode("utf-8", "replace")))
    log("---- cam.cgi handshake + allmenu ----")
    log(call_camcgi(["allmenu", "--host", IP, "--port", str(port), "--out", "tmp/allmenu_%d.xml" % port]))
    log("---- inject capability ----")
    log(call_inject(["capability", "--host", IP, "--port", str(port)]))
    for t in ("pictmode", "recmode", "photo_format", "raw_bit", "drive_mode"):
        log("get %-14s -> %s" % (t, call_inject(["get", t, "--host", IP, "--port", str(port)])))


def fire(port):
    log("---- FIRE hrs_composite ----")
    log(call_inject(["recipe", "hrs_composite", "--host", IP, "--port", str(port)]))


def main():
    log("hunt start ip=%s dur=%ds ports=%s fire=%s" % (IP, DUR, PORTS, FIRE))
    deadline = time.time() + DUR
    while time.time() < deadline:
        hit = [p for p in PORTS if is_open(p)]
        if hit:
            log("SERVICE WINDOW OPEN %s" % hit)
            for p in hit:
                fingerprint(p)
            if FIRE:
                fire(hit[0])
            base = hit[0]
            log("holding watch on %d ..." % base)
            while time.time() < deadline and is_open(base):
                time.sleep(4)
            log("service closed on %d" % base)
            return
        time.sleep(0.25)
    log("hunt timeout, no service window")


if __name__ == "__main__":
    main()
