# -*- coding: utf-8 -*-
# 真机连通自检器: NCM 网卡发现 -> 网关连通 -> capability/能力表 -> 目标 TYPE 值域 -> 结论
import subprocess, socket, json, re, sys, os, urllib.request, urllib.parse

EXPECT_TYPES = ["4K_PHOTO","4K_PHOTO_ASPECT","6K4K_PHOTO","HLG_PHOTO","PHOTO_FORMAT","RAW_BIT",
                "DRIVE_MODE","AUTO_BRACKET","BRACKET_HDR","BRACKET_TYPE","BRACKET_EXPOSURE",
                "HRS_QUALITY","HRS_PICTSIZE","4K_PHOTO_LOOP_REC"]
CANDIDATES = ["192.168.54.1","192.168.54.10","192.168.0.1"]

def http_get(host, path, params, timeout=4.0):
    url = "http://%s%s?%s" % (host, path, urllib.parse.urlencode(params)) if params else "http://%s%s" % (host, path)
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as r:
            return {"ok": True, "status": r.status, "body": r.read().decode("utf-8","replace")}
    except Exception as e:
        return {"ok": False, "err": repr(e), "url": url}

def main():
    print("="*72)
    print("DC-S9 TrackF 真机连通自检")
    print("="*72)
    host = None
    for ip in CANDIDATES:
        # TCP 层真实连通测试(HTTP 而非端口探测, 防 TUN 假连通)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(2.0)
        try:
            s.connect((ip, 80)); s.close()
        except Exception:
            print("  [TCP ] %s:80 不可达" % ip); continue
        # HTTP 层验证: 直接打 getstate
        r = http_get(ip, "/cam.cgi", {"mode":"getstate"}, 4.0)
        if r["ok"]:
            print("  [HTTP] %s getstate OK -> %r" % (ip, r["body"][:120]))
            host = ip; break
        else:
            print("  [HTTP] %s TCP通但HTTP失败: %s  (疑似 TUN 假连通)" % (ip, r["err"]))
    if not host:
        print("\n结论: 未发现真实相机 HTTP 端点。")
        print("  - 确认相机已切 USB-NCM/网络图传模式, 电脑出现 192.168.54.x 网卡")
        print("  - 关闭 FlClash/代理或为 192.168.54.0/24 加直连路由")
        return 1
    print("\n目标主机: %s" % host)
    print("\n-- capability --")
    cap = http_get(host, "/cam.cgi", {"mode":"getinfo","type":"capability"}, 6.0)
    body = cap.get("body","") if cap["ok"] else ""
    print("  ok=%s len=%d" % (cap["ok"], len(body)))
    if cap["ok"]:
        # 提取目标 TYPE 上下文片段
        found = []
        for t in EXPECT_TYPES:
            m = re.search("NET_DATA_SETTING_TYPE_"+t+r".{0,220}", body)
            if m:
                found.append((t, m.group(0)[:220]))
        print("\n-- 目标 TYPE 值域(自动解析) --")
        for t, frag in found:
            # 从片段里挖 value 候选
            vals = re.findall(r"<value>([^<]+)</value>|value[\"'\s:=]+([A-Za-z0-9_:+\-\.]+)", frag)
            vs = [a or b for a,b in vals]
            print("  %-24s %s" % (t, ", ".join(vs) if vs else "(见片段)"))
            if not vs: print("      片段: %r" % frag)
        miss = [t for t in EXPECT_TYPES if t not in [x[0] for x in found]]
        if miss: print("  capability 未列出: %s (不代表不可用, 值域可能藏在扩展节点)" % ", ".join(miss))
        open("D:/DSH/work/lumix-s9-mod/tmp/capability_last.xml","w",encoding="utf-8").write(body)
        print("\n  原始 capability 已存 tmp/capability_last.xml (%d bytes)" % len(body))
    print("\n下一步:")
    print("  1) 值域确认后: python tools/mlphoto_inject.py probe <feat> --dry-run")
    print("  2) 冒烟:      python tools/mlphoto_inject.py recipe hrs_composite --host %s" % host)
    return 0

if __name__ == "__main__":
    sys.exit(main())
