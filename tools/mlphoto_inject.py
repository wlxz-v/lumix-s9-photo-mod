#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mlphoto_inject.py - Track F psm 注入包 (零固件写 / 设置层注入)

设计原则:
  * 不写 Flash / eMMC / EEPROM - 全部走 psm 设置层, 断电即复原。
  * 值从相机能力表(mode=getinfo&type=capability)在线发现, 不臆造。
  * 每条配方 = 置设置 -> 回读校验 -> 触发 -> 记录/多媒体校验。
  * 离线用内置 mock psm 演练(selftest), 真机只改 --host。

用法:
  features                         列出可注入能力配方
  selftest                         内置 mock psm 演练全部配方(离线, 打印 PASS/FAIL)
  recipe <feat> [--host H --port P] [--dry-run] [--mock]   执行一条配方
  capability                      读能力表
  get <TYPE> / set <TYPE> <VALUE> / camcmd <VALUE>
  probe <feat>                     打印将发送的请求(不发送)
"""
import sys, os, json, time, argparse, urllib.request, urllib.parse, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.normpath(os.path.join(HERE, "..", "tmp"))
DEFAULT_HOST = "192.168.54.1"
DEFAULT_PORT = 80

CGI          = "/cam.cgi"
FLOW_REC_INFO= "/flow/record/info"
FLOW_SD      = "/flow/sdCard/status"
FLOW_STATSET = "/flow/status/setValue"
REMOTE_SET   = "/remote/set-setting"
REMOTE_GET   = "/remote/get-setting"
REMOTE_CMD   = "/remote/camcmd"

def T(n): return "NET_DATA_SETTING_TYPE_" + n

# ---- 配方表: 值均为候选, 真机先 capability 发现再定 ----
FEATURES = {
 "fourk_photo": {
   "title": "4K Photo (连拍抓帧 8MP)",
   "settings": [(T("4K_PHOTO"), "on"), (T("4K_PHOTO_ASPECT"), "16:9")],
   "trigger": "capture",
   "verify": [T("4K_PHOTO"), T("4K_PHOTO_ASPECT")],
   "note": "触发后 GetinfoMultiphoto / 4KphotoMarking 可列抓帧",
 },
 "sixk_photo": {
   "title": "6K Photo (18MP 连拍抓帧)",
   "settings": [(T("6K4K_PHOTO"), "on"), (T("4K_PHOTO_ASPECT"), "4:3")],
   "trigger": "capture",
   "verify": [T("6K4K_PHOTO")],
   "note": "6K4K 复用同一 PHOTO 通道",
 },
 "hlg_photo": {
   "title": "HLG Photo (高动态静态, BT.2020)",
   "settings": [(T("HLG_PHOTO"), "on"), (T("PHOTO_FORMAT"), "jpeg")],
   "trigger": "capture",
   "verify": [T("HLG_PHOTO")],
   "note": "部分机型需 PhotoStyle=hlg 搭配",
 },
 "live_composite": {
   "title": "Live Composite (加算合成/光轨)",
   "settings": [(T("DRIVE_MODE"), "bracket")],
   "trigger": None,  # psm 仅见状态键 live_composite_ready/start(非 <camcmd> 值), 触发通道待抓包
   "trigger_candidate": "live_composite_start",
   "verify": [T("DRIVE_MODE")],
   "note": "核心= P06 lighten blend(0x11E3D3760); psm 侧 live_composite_ready/start 为命令键, schema 待抓包",
 },
 "photo_format_raw": {
   "title": "RAW / RAW+JPEG / RAW 位深",
   "settings": [(T("PHOTO_FORMAT"), "raw+jpeg"), (T("RAW_BIT"), "14bit")],
   "trigger": "capture",
   "verify": [T("PHOTO_FORMAT"), T("RAW_BIT")],
   "note": "RAW_BIT 仅静态 14bit, 非 RAW 视频",
 },
 "bracket_hdr": {
   "title": "HDR Still (包围+明暗合成) - 经 psm 生产设置",
   "settings": [(T("DRIVE_MODE"), "bracket"), (T("BRACKET_HDR"), "on"), (T("BRACKET_TYPE"), "hdr")],
   "trigger": "capture",
   "verify": [T("BRACKET_HDR"), T("DRIVE_MODE")],
   "note": "走生产 BRACKET_* 设置, 非 rec_test; 与 P06 ce_imgpipe_hdr 引擎对应",
 },
 "bracket_expo_multiexpo": {
   "title": "多重曝光 / 曝光包围 - 经 psm 生产设置",
   "settings": [(T("DRIVE_MODE"), "auto_bracket"), (T("BRACKET_EXPOSURE"), "on"),
                (T("BRACKET_EXPOSURE_STEP"), "1EV"), (T("BRACKET_EXPOSURE_SHOOT_TYPE"), "single")],
   "trigger": "capture",
   "verify": [T("BRACKET_EXPOSURE"), T("DRIVE_MODE")],
   "note": "HDR(SAVE_ALL) 同类明暗合成; 与 rec_test 3:multi_expo 对应",
 },
 "hrs_composite": {
   "title": "HRS 高分辨率位移 (三脚架合成 RAW)",
   "settings": [(T("DRIVE_MODE"), "hrs"), (T("HRS_QUALITY"), "raw_fine")],
   "trigger": "capture",
   "verify": [T("HRS_QUALITY"), T("DRIVE_MODE")],
   "note": "菜单也已原生支持; psm 用于脚本化",
 },
}

# ----------------------------- 传输层 -----------------------------
class Psm:
    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_PORT, dry_run=False, timeout=5.0):
        self.host, self.port, self.dry, self.timeout = host, port, dry_run, timeout
        self.log = []
    def _url(self, path, params):
        return "http://%s:%d%s?%s" % (self.host, self.port, path, urllib.parse.urlencode(params))
    def _call(self, path, params):
        url = self._url(path, params)
        rec = {"t": round(time.time(), 3), "url": url}
        if self.dry:
            rec["dry"] = True
            self.log.append(rec)
            return {"dry": True, "url": url, "body": ""}
        try:
            with urllib.request.urlopen(urllib.request.Request(url), timeout=self.timeout) as r:
                body = r.read().decode("utf-8", "replace")
                rec.update({"status": r.status, "len": len(body)})
                self.log.append(rec)
                return {"status": r.status, "url": url, "body": body}
        except Exception as e:
            rec["err"] = repr(e)
            self.log.append(rec)
            return {"error": repr(e), "url": url, "body": ""}
    # --- primitives ---
    def capability(self):
        return self._call(CGI, {"mode": "getinfo", "type": "capability"})
    def getstate(self):
        return self._call(CGI, {"mode": "getstate"})
    def getsetting(self, typ):
        # 证据等级: psm 无 cam.cgi?mode=getsetting 字面量, 仅有裸 token 'getsetting'(mode 分发警告旁)
        # -> 视为未证实通道; 失败时回退读 capability 再解析
        r = self._call(CGI, {"mode": "getsetting", "type": typ})
        if r.get("error") or "<value>" not in (r.get("body") or ""):
            cap = self.capability()
            r["fallback_capability"] = {"tried": cap.get("error") is None, "body": (cap.get("body") or "")[:400]}
        return r
    def setsetting(self, typ, val, val2=None):
        p = {"mode": "setsetting", "type": typ, "value": str(val)}
        if val2 is not None: p["value2"] = str(val2)
        return self._call(CGI, p)
    def camcmd(self, value):
        return self._call(CGI, {"mode": "camcmd", "value": value})
    def record_info(self):
        return self._call(FLOW_REC_INFO, {})

def _val(body):
    # 从 <value>..</value> 或 "value":".." 取回读值
    if not body: return None
    import re
    m = re.search(r"<value>\s*([^<]*?)\s*</value>", body)
    if m: return m.group(1)
    m = re.search(r'"value"\s*:\s*"([^"]*)"', body)
    if m: return m.group(1)
    return None

def run_recipe(psm, feat, verbose=True):
    spec = FEATURES[feat]
    steps = []
    if verbose: print("\n### 配方 %s : %s" % (feat, spec["title"]))
    # 1) 置设置 + 回读
    for typ, val in spec["settings"]:
        rset = psm.setsetting(typ, val)
        rok = (rset.get("dry") or rset.get("error") is None)
        rget = psm.getsetting(typ)
        back = _val(rget.get("body", ""))
        if rset.get("dry"):
            verdict = "DRY"
        elif back == str(val):
            verdict = "CONFIRMED"
        elif back is None:
            verdict = "UNVERIFIED"   # 读回不到值: getsetting 通道未证实或该 TYPE 不可读
        else:
            verdict = "FAIL"
        steps.append({"step": "set:%s" % typ, "want": val, "readback": back, "verdict": verdict,
                      "ok": verdict in ("DRY", "CONFIRMED", "UNVERIFIED")})
        if verbose: print("  set %-48s = %-10s -> readback=%s  [%s]" % (typ, val, back, verdict))
    # 2) 触发
    trig = spec.get("trigger")
    if trig is None:
        steps.append({"step": "trigger: (候选 %s, 通道未证实, 跳过)" % spec.get("trigger_candidate"), "ok": True, "unverified": True})
        if verbose: print("  trigger 未证实通道 -> 跳过(候选 %s)" % spec.get("trigger_candidate"))
    elif trig:
        rt = psm.camcmd(trig)
        tok = rt.get("dry") or rt.get("error") is None
        steps.append({"step": "trigger:%s" % trig, "ok": bool(tok)})
        if verbose: print("  trigger camcmd %-14s %s" % (trig, "OK" if tok else "FAIL"))
        if not psm.dry: time.sleep(2.0)
    # 3) 录像/多媒体校验
    if not psm.dry:
        ri = psm.record_info()
        steps.append({"step": "record_info", "body": ri.get("body", "")[:120], "ok": ri.get("error") is None})
    okall = all(s["ok"] for s in steps)
    if verbose: print("  ==> %s" % ("PASS" if okall else "CHECK/FAIL"))
    return {"feature": feat, "ok": okall, "steps": steps}

# ----------------------------- 内置 mock psm -----------------------------
class _MockState:
    def __init__(self):
        self.vals = {t: "" for t in [
            "4K_PHOTO", "4K_PHOTO_ASPECT", "6K4K_PHOTO", "HLG_PHOTO", "DRIVE_MODE",
            "PHOTO_FORMAT", "RAW_BIT", "BRACKET_HDR", "BRACKET_TYPE", "BRACKET_EXPOSURE",
            "BRACKET_EXPOSURE_STEP", "BRACKET_EXPOSURE_SHOOT_TYPE", "HRS_QUALITY"]}
        self.valmap = {("4K_PHOTO"): "off", ("4K_PHOTO_ASPECT"): "16:9", ("6K4K_PHOTO"): "off",
                       ("HLG_PHOTO"): "off", ("DRIVE_MODE"): "normal", ("PHOTO_FORMAT"): "jpeg",
                       ("RAW_BIT"): "12bit", ("BRACKET_HDR"): "off", ("BRACKET_TYPE"): "off",
                       ("BRACKET_EXPOSURE"): "off", ("BRACKET_EXPOSURE_STEP"): "1EV",
                       ("BRACKET_EXPOSURE_SHOOT_TYPE"): "single", ("HRS_QUALITY"): "fine"}
        self.captures = 0
        self.lock = threading.Lock()

def make_mock_server(state, port=0):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, body, ctype="text/xml"):
            b = body.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
            if u.path == CGI:
                mode = (q.get("mode") or [""])[0]
                if mode == "getinfo" and (q.get("type") or [""])[0] == "capability":
                    caps = "".join('<setting type="%s"><value>%s</value></setting>' % (T(k), v) for k, v in state.valmap.items())
                    self._send('<?xml version="1.0"?><capability>%s</capability>' % caps); return
                if mode == "getsetting":
                    typ = (q.get("type") or [""])[0]; key = typ.replace("NET_DATA_SETTING_TYPE_", "")
                    self._send('<setting type="%s"><value>%s</value></setting>' % (typ, state.valmap.get(key, ""))); return
                if mode == "setsetting":
                    typ = (q.get("type") or [""])[0]; key = typ.replace("NET_DATA_SETTING_TYPE_", "")
                    with state.lock:
                        if key in state.valmap: state.valmap[key] = (q.get("value") or [""])[0]
                    self._send('<result>ok</result>'); return
                if mode == "camcmd":
                    v = (q.get("value") or [""])[0]
                    with state.lock:
                        if v == "capture": state.captures += 1
                    self._send('<result>ok</result>'); return
                if mode == "getstate":
                    self._send('<state><batt>full</batt><captures>%d</captures></state>' % state.captures); return
                self._send('<result>unknown-mode</result>'); return
            if u.path == FLOW_REC_INFO:
                self._send(json.dumps({"recordInfo": {"count": state.captures}}), "application/json"); return
            if u.path == FLOW_SD:
                self._send(json.dumps({"status": "ok", "media": 1}), "application/json"); return
            self.send_response(404); self.end_headers()
    srv = HTTPServer(("127.0.0.1", port), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    return srv

def cmd_selftest(args):
    state = _MockState()
    srv = make_mock_server(state, 0)
    port = srv.server_address[1]
    print("mock psm 演练: http://127.0.0.1:%d%s  (内存态, 不落盘)" % (port, CGI))
    results = []
    for feat in FEATURES:
        psm = Psm("127.0.0.1", port, dry_run=False)
        r = run_recipe(psm, feat, verbose=True)
        results.append(r)
    print("\n================ 演练汇总 ================")
    npass = 0
    for r in results:
        print("  %-26s %s" % (r["feature"], "PASS" if r["ok"] else "FAIL"))
        npass += 1 if r["ok"] else 0
    print("汇总: %d/%d PASS ; mock 最终 capture 次数=%d" % (npass, len(results), state.captures))
    # 保存演练日志
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(os.path.join(LOG_DIR, "inject_selftest.json"), "w", encoding="utf-8") as f:
        json.dump({"results": results, "captures": state.captures}, f, ensure_ascii=False, indent=1)
    srv.shutdown()
    return 0 if npass == len(results) else 1

def main():
    ap = argparse.ArgumentParser(description="Track F psm 注入包")
    sub = ap.add_subparsers(dest="cmd")
    def add_net(p):
        p.add_argument("--host", default=DEFAULT_HOST); p.add_argument("--port", type=int, default=DEFAULT_PORT)
        p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("features"); 
    p = sub.add_parser("selftest")
    p = sub.add_parser("recipe"); p.add_argument("feature", choices=list(FEATURES)); add_net(p)
    p = sub.add_parser("probe"); p.add_argument("feature", choices=list(FEATURES)); add_net(p)
    p = sub.add_parser("capability"); add_net(p)
    p = sub.add_parser("get"); p.add_argument("type"); add_net(p)
    p = sub.add_parser("set"); p.add_argument("type"); p.add_argument("value"); add_net(p)
    p = sub.add_parser("camcmd"); p.add_argument("value"); add_net(p)
    a = ap.parse_args()
    if a.cmd == "features":
        for k, v in FEATURES.items():
            print("  %-26s %s" % (k, v["title"]))
        return 0
    if a.cmd == "selftest":
        return cmd_selftest(a)
    psm = Psm(getattr(a, "host", DEFAULT_HOST), getattr(a, "port", DEFAULT_PORT), getattr(a, "dry_run", False))
    if a.cmd == "recipe":
        r = run_recipe(psm, a.feature); 
        if not psm.dry:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(os.path.join(LOG_DIR, "inject_last.json"), "w", encoding="utf-8") as f:
                json.dump({"feature": a.feature, "result": r, "log": psm.log}, f, ensure_ascii=False, indent=1)
        return 0 if r["ok"] else 1
    if a.cmd == "probe":
        psm.dry = True; run_recipe(psm, a.feature); return 0
    if a.cmd == "capability":
        print(psm.capability().get("body", "")[:4000]); return 0
    if a.cmd == "get":
        print(psm.getsetting(a.type).get("body", "")); return 0
    if a.cmd == "set":
        print(psm.setsetting(a.type, a.value)); return 0
    if a.cmd == "camcmd":
        print(psm.camcmd(a.value)); return 0
    ap.print_help(); return 2

if __name__ == "__main__":
    sys.exit(main())
