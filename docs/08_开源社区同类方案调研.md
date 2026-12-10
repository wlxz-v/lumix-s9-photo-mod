# 24 开源社区同类方案调研（Track F）

调研时间：2026-12-09。范围：LUMIX 固件 mod / cam.cgi 协议逆向 / RAM-only 解锁器。
目标：给 DC-S9 Track F 隐藏拍照解锁找可复用的现成方案，避免重复造轮子。

---

## 一、结论摘要

1. **S9 这一代已经有成熟的社区项目**，而且方法论和我们完全一致（RAM-only、零 flash 写、SD 卡自动执行）。最接近的是 Magic Lumix（S9 6K XPAN 48fps）与 S5 Unlocker（WebUSB RAM patch）。
2. **cam.cgi 的握手被完整公开了**：三代 accctrl（req_acc / req_acc_a / req_acc_g + req_acc_e），并且明确了「相机必须在 Wi-Fi Remote shooting 模式，AP 模式下第一次连接会在机身上弹授权框」。这解释了我们的卡点——我们只连了 AP，没进 Remote 模式，所以服务端根本没监听。
3. **解锁的真正钥匙是 `getinfo&type=allmenu`**：相机自己会把整棵菜单树吐出来，每个条目带 `cmd_mode / cmd_type / cmd_value`，也就是 `setsetting` 的精确参数串。不用再猜 `NET_DATA_SETTING_TYPE_*`，直接读。
4. **USB Service Mode 是社区通用入口**：G9 用「Playback + AF/AE LOCK 开机」进服务模式，Zadig 换 WinUSB，12 秒注入。我们在 S9 上已经拿到 PID_FFFE 控制台，路径是通的，只差 WinUSB/WebUSB 这一层。

---

## 二、可复用的开源项目

| 项目 | 机型/固件 | 做法 | 对我们的价值 |
|---|---|---|---|
| [sapoepsilon/lumix-remote](https://github.com/sapoepsilon/lumix-remote) | S5 / S5IIX / G9II | Mac web app + CLI；Wi-Fi/蓝牙双通道；`docs/protocol-research.md` 是全公开最全的 cam.cgi 文档 | **协议字典**：握手三代、端口 80/60606/50001、allmenu、live view UDP、UPnP Browse |
| [rileydeacon/s5-unlocker](https://github.com/rileydeacon/s5-unlocker) | DC-S5 fw2.9 | WebUSB，Chrome 直接连；临时 RAM 模式 + 可选 always-on（写空 flash 挂 helper）；解锁 6K Open Gate / 3K 60p / CinemaScope / 0% NR | **最像我们的模板**：功能表结构、菜单图标不同步的已知怪癖、MIT 协议 |
| [anthtogs/lumix-g9-ram-unlocker](https://github.com/anthtogs/lumix-g9-ram-unlocker) | DC-G9 fw2.7 | 服务模式（Playback + AF/AE LOCK 开机）→ Zadig WinUSB → 12 秒注入 → WB 键开 Magic Menu | **服务模式 + 注入节奏**，还有机内 Magic Menu 覆盖层的实现思路 |
| [frxncyyy/nova](https://github.com/frxncyyy/nova) | GX80 / GX85 / GX7M2 | SD 卡固件 mod：胶片模拟、Real-Time LUT、V-Log L、Open Gate、S9 风格菜单、1080p 摄像头 | **SD 卡启动 hook**（与我们 magiclumix 同路线），可对照它的 boot 注入点 |
| [flickering-star/lumix-firmware-research](https://github.com/flickering-star/lumix-firmware-research) | GM1 / GM5 / GX9 | 服务 USB 逆向、固件补丁 delta、updater 发布链 | **服务 USB 文档**与我们 S9 的 HJ Shell 高度对应 |
| [peci1/lumix-link-desktop](https://github.com/peci1/lumix-link-desktop) · [auberginehill/panasonic-html-image-app](https://github.com/auberginehill/panasonic-html-image-app) | 通用 | 纯 HTML 的 cam.cgi 客户端，下拉框里直接列了 `allmenu` | **现成的请求样本**，抓包/对照用 |

补充线索：Magic Lumix 本体由 Sosang（GitHub）+ Andrew Reid（EOSHD）维护，S9 已演示 6K XPAN 48fps，fw2.1 已支持；Patreon 放早期版本。

---

## 三、从社区文档直接拿到的硬事实

### 1. 传输与端口
- 控制面：`GET http://<ip>/cam.cgi?mode=..&type=..&value=..&value2=..`，**端口 80**，回 XML `<camrply><result>ok</result>...`，`Server: Panasonic`。
- 旁路服务：UPnP 描述 `http://<ip>:60606/Lumix/Server0/ddd`；ContentDirectory SOAP `:60606/Server0/CDS_control`；文件下载 `:50001/<name>`。
- **前提：相机必须在 Wi-Fi "Remote shooting" 模式**；纯 AP 模式下第一次连接会在机身弹授权框。

### 2. 握手三代（按顺序试）
1. 老机型：`mode=accctrl&type=req_acc&value=<uuid>&value2=<device name>` → `ok,<camera>,remote,encrypted`
2. `type=req_acc_a`，同参数
3. 新机型（S5IIX / G9II）：`type=req_acc_g` → `ok,<8位hex nonce>`；再循环 `type=req_acc_e&value=..&value2=..`，等待期间回 `ok_under_research_no_msg`，约 1 秒重试一次
   - 变体 A：value/value2 = UDN 去掉 `uuid:` 的小写 hex + 设备名小写 hex
   - 变体 B：nonce 小端 uint32，对 9 个常量做 XOR 后大端拼接（我们已实现）
4. 成功后每个请求带 `X-SESSION_ID: <id>`，并 `setsetting&type=device_name&value=<name>`

### 3. 命令要点（对 Track F 直接有用）
- `mode=camcmd&value=recmode` / `playmode`：**必须先切**，否则 live view 和 capture 全失败
- `mode=getinfo&type=capability`、`type=allmenu`（整棵菜单树 + cmd_mode/cmd_type/cmd_value）、`type=curmenu`（启用位）、`type=lens`
- `mode=camcmd&value=capture` / `capture_cancel`
- `mode=setsetting&type=<t>&value=<v>`
- Live view：`mode=startstream&value=<udp port>`（避开 50001/60606）
- 会话超时：不轮询就掉线（getstate 每 1–2 秒）

### 4. 服务模式与注入（G9 路线，可直接照抄节奏）
1. 模式盘 P、驱动盘 Single
2. 按住 Playback + AF/AE LOCK 同时开机 → USB Service Mode
3. Zadig → List All Devices → 选相机 → WinUSB
4. 浏览器点 Unlock，约 12 秒
5. 拔线，回拍摄模式，WB 键开 Magic Menu

这与我们 S9 的 `read_ow/write_ow 9340` 控制台是同一层能力，只是他们走 WinUSB bulk，我们走 CDC shell。

---

## 四、对我们 Track F 的三条修正

1. **Wi-Fi 路线不是错的，是少了握手**。之前一直连不上是因为相机停在纯 AP 待机，psm 不监听；必须先在机身选 `Remote Shooting & View`，然后**先 accctrl 握手再 getstate**，否则只会被拒。
2. **解锁不再靠猜**。拿到 `allmenu` 就能确认 S9 固件里到底有没有 `4K_PHOTO / HLG_PHOTO / PHOTO_FORMAT / RAW_BIT / HDR / MULTI_EXPO / LIVE_COMPOSITE` 这些条目，以及它们的 `cmd_value` 原文。有就 `setsetting` 点亮；没有就是固件裁掉了，转 USB 服务模式打内存。
3. **优先对齐 S5 Unlocker 的形态**：RAM-only、MIT、WebUSB、临时模式 + 可选 always-on。我们 S9 的注入包照这个结构收敛，交付物才通用。

---

## 五、本轮已落地

- 新增 `tools/mlphoto_camcgi.py`：完整实现三代 accctrl 握手（含 G9II 的 9 常量 XOR 变体）、`X-SESSION_ID` 透传，子命令 `handshake / allmenu / capability / curmenu / lens / getstate / raw`；`allmenu` 会按 4K_PHOTO / 6K / HLG / PHOTO_FORMAT / RAW_BIT / HDR / MULTI_EXPO / LIVE_COMPOSITE / BRACKET / DRIVE_MODE / PICTMODE 自动关键词命中统计并存盘到 `tmp/allmenu_<port>.xml`。
- `tools/mlphoto_hunt.py` 增强：窗口一开，先跑 `mlphoto_camcgi.py allmenu`，再跑 capability / get / recipe。
- 本轮 hunter：job `bash-baff881603a94992`，60 分钟，0.25 秒轮询，`--fire` 模式。

---

## 六、下一步动作清单

1. 相机进 `MENU → Wi-Fi → Wi-Fi Function → New Connection → Remote Shooting & View`，保持屏幕不熄。
2. 窗口一开，hunter 自动：握手套 → `allmenu` 落盘 → 关键词命中 → capability → get ×5 → `recipe hrs_composite`。
3. 看 `tmp/allmenu_80.xml` 里有没有 4K_PHOTO / HLG / PHOTO_FORMAT / HDR 条目。有值就照抄 `cmd_value` 写进配方；没有就切 USB 服务模式走 RAM patch（对齐 S5 Unlocker）。
4. 若走 USB：先做 WinUSB/Zadig 识别（我们已有 PID_FFFE 控制台），再照 G9 的 12 秒注入节奏，把 HDR/multi_expo 的两个函数体（`vRecTest_StartTestHrs` @0x11E3D2390、`ce_imgpipe_hdr` @0x11E4194E0）做成 RAM 补丁。
