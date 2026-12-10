# lumix-s9-photo-mod

Panasonic **LUMIX DC-S9**（Venus Engine / MC8259 / FW **0210**）**隐藏拍照能力**研究项目。

> 项目定位：这是一个**实验台账**，不是成品解锁器。核心价值是把「哪些路走通了、哪些被证伪、为什么被证伪」逐字节记录下来，避免后来者重复投入。

本项目从 [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod)（录像规格解锁：ProRes 422 / All-Intra / HFR / CinemaScope）中剥离出来，只保留拍照侧内容。录像侧的 13 档 PASS 成果、菜单补丁工具不在本仓。

---

## 一句话现状

**拍照计算能力（HDR / HRS / 多重曝光 / 明暗合成 / RAW 显影）确实编译在固件里，但没有找到任何能真正出片的入口。**

三年交叉证据（S9 菜单 XML、psm 用户态二进制、P05/P06/P09 固件分区）收敛到同一结论：这些能力的**引擎在、菜单不在、派发被裁剪**。工厂自检命令 `rec_test` 的 25 个入口里，22 个是空壳，1 个是空转，1 个进引擎但落不了盘，只有 1 个（对焦）真能跑。

---

## 目录

```
docs/
  01_探索路径与可行性.md          目标 / 方法 / T1-T2 能力分层
  02_可直接菜单解锁清单.md        无需改固件就能拿到的项（HRS / 包围 / PhotoStyle / 定时）
  03_离线固件验证报告.md          纯静态镜像核验：哪些是真实代码、哪些是空壳
  04_psm注入包.md                 psm HTTP 设置层注入方案（8 配方 + 端点表）
  05_BUG复核与真机测试SOP.md      B1-B12 踩坑台账 + 真机前置门
  06_真机测试流程引导.md          第 0-7 步逐步引导 + 红线
  07_全功能分级_路径与难度.md     37 项能力 × 6 条路径 × ★-★★★★★ 难度
  08_开源社区同类方案调研.md      Magic Lumix / S5 Unlocker / cam.cgi 逆向
  09_实机验证_com_hidden_caps.md  首次真机记录（含后被推翻的 HDR 结论）
  10_rec_test全表遍历_失败清单.md ★ 最新：25 项全表实测 + 反汇编根因 + 失败清单
tools/
  mlphoto_scan.py        静态探针：跨分区搜拍照符号 / QID 分类（selftest 23/23）
  mlphoto_s9.py          特性规划器：5 个 CANDIDATE 特性，只对 VERIFIED 生成写入
  mlphoto_inject.py      psm 注入包：8 配方 + 内置 mock psm + selftest 8/8
  mlphoto_preflight.py   TCP+HTTP 双层探测，拉 capability
  mlphoto_camcgi.py      cam.cgi 客户端（getinfo/getstate/setsetting/camcmd）
  mlphoto_sym.py         符号定位辅助
  mlphoto_xref.py        交叉引用扫描
  mlphoto_hunt.py        多 token 批量搜索
  fw_locate.py           P05/P06/P09 分区自动定位（含 md5 校验）
data/                    机器可读证据
evidence/                真机截图 / 测量图（不入库二进制）
```

---

## 必须先读：三条硬结论

### 1. 主菜单表里没有拍照项

DC-S9 只有一张 12 字节步长的总菜单表 `0x10FA00FB0`（142 行），按 QID 描述表 `0x10FA54D28` 做 fmt 分类，全部落在 `freq 5/6/9/11` —— 全是**录像格式**。拍照计算模式不在其中，所以 Track A 式的「扩表 + 翻指针」菜单注入对拍照**完全无效**。

### 2. psm 认一半，引擎不认另一半

`psm` 二进制里确实有 `NET_DATA_SETTING_TYPE_4K_PHOTO` / `_6K4K_PHOTO` / `_HLG_PHOTO` / `_HRS_QUALITY` / `_BRACKET_HDR` / `_AUTO_BRACKET` / `_DRIVE_MODE` / `_PHOTO_FORMAT` 这一整套设置类型 —— 这些是**用户态串，不在 P05/P06/P09 固件分区里**，在 psm 里。

但在 P05/P06/P09 里搜 `HRS_QUALITY` / `6K4K_PHOTO` / `HLG_PHOTO` / `BRACKET_HDR` / `DRIVE_MODE` / `PHOTO_FORMAT` **全部未命中**，只有 `4K_PHOTO` 命中三处（`p05:0x1112E864F`、`p06:0x11E090C4C`、`p06:0x11E090E5B`）。

也就是说：psm 能下发这些设置，但固件侧接收方不存在。设置会被静默丢弃。

### 3. rec_test 是诊断口，不是拍摄入口

`rec_test` 有完整的 usage 表（25 项）、完整的分发任务名 `vRecTest_TaskMain`（`0x11E3D3A70`）、每个功能都有 banner 字符串 —— 但 **usage 表只是帮助文本指针数组**（`0x11CBB7D10` 起 23 个 qword），真正的分发表在 P06 压缩段里，运行时才解压到 RAM，静态镜像中 ADRP/ADR 扫描 **0 命中**。

结果：22 项走进空壳，只有 `1 auto_focus` 真闭环。详见 [docs/10](docs/10_rec_test全表遍历_失败清单.md)。

---

## 真机通道（USB 服务模式）

不需要 Wi-Fi、不需要 AP、不需要图传。全部走 USB：

```
服务模式 PID 04DA:2370
  → 写 RAM word 9340 = 1（Selector ACK，不动 EEPROM）
  → 拔插 USB
  → 0400:FFFE + COM3（HJ Shell v0.02 on MC8259）
```

COM3 上可用：`version` / `help`（200+ 工厂命令）/ `dq` `eq`（读写内存）/ `rec_test` / `rec_mode_ctrl` / `set_capture_param` / `sfwinfo` 等。

**判据铁律**：`netsh wlan connect` 对不存在的 SSID 会谎报成功；USB 服务模式下 Wi-Fi 协议栈根本不启动（`PID_2370` 在），所以任何「连上相机热点」的尝试都是死路。走 USB。

---

## 安全边界（红线）

- **RAM-only**：全部实验只写 RAM，断电 / 拔电池即 100% 复原。
- **不碰 EEPROM 禁区** `0x10F810000..0x10F9163FF`（标定数据，写坏不可逆）。
- **不写菜单 slot**：`menu slot ↔ res_id` 有启动自洽校验，写错会触发「请关闭相机重新打开」甚至变砖。
- **不执行 `rec_test 9`（rom_write）/ `rec_test 23`（factory_inspection）**：标定路径。
- 固件镜像不入库；`fw_locate.py` 只读用户自备的解包分区。

---

## 下一步（待做）

1. 用 `dq` 拉 `0x11E3D3000`–`0x11E3D3B00` 的 **RAM 镜像**，反汇编真实分发表，看 25 个 type 到底指向哪里。
2. 转 `rec_mode_ctrl` / `rec_sh_burst` / `set_capture_param` / `mov_test` 四条控制台命令，它们比 `rec_test` 更接近正式拍摄流程。
3. 重定位 psm 二进制（`rglob` 在旧路径下返回空，需找 `rootfs/usr/pvc/bin/psm`），确认 `NET_DATA_SETTING_TYPE_*` 的真实上下文。
4. 退出服务模式、正常开机，直接看机身拍照菜单里到底有没有 HRS / 4K 照片 / 6K / HLG / 包围 —— 这是用户最初的问题，还没在正常 boot 下回答过。

---

## 免责

本项目仅供**设备所有者在自己的机器上**做固件研究。所有操作都可能让相机重启、黑屏、丢设置，极端情况下需要送修。风险自负。不附带任何厂商固件镜像。
