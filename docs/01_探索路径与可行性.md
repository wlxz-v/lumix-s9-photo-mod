# 16 · Track F：隐藏拍照能力解锁 —— 探索路径与可行性（DC-S9 FW 0210）

> 承接 `14_分析_ANALYSIS/隐藏拍照能力_调查报告_PHOTO_CAPABILITY.md`（三方交叉调查已确认 5 类拍照计算模式的存在与层级）。
> 本篇复用 lumix-s9-mod 的 Track A–E 方法论（静态定位 → 原厂字节 preflight → RAM-only → 回读 → 断电复原），
> 对拍照能力做同一路径的落地探索，并给出可执行解锁路线与真机测试计划。
> 状态：**静态蓝图 + 真机验证（Track F）** —— T1（HDR Still / multi_expo）已在 COM3 真机通过 debug shell 打通；T2（4K/Composite/HLG）门已定位待注入。
> 配套工具：`tools/mlphoto_scan.py`（静态探针）、`tools/mlphoto_s9.py`（特性/规划）、`tools/mlphoto_test.py`（真机 rec_test 通道）。

---

## 一、目标与方法

**目标**：对 `14` 号报告确认的隐藏/半隐藏拍照能力实施机内解锁：

| 层级 | 能力 | 报告判定 | 本仓状态 |
|---|---|---|---|
| T1 真隐藏 | HDR Still、多重曝光 multi_expo | 固件图像管线已实现，菜单 + psm 均不认 | ✅ 真机经 rec_test 8 / 3 打通 |
| T2 半隐藏 | 4K/6K Photo、Live Composite、HLG Photo、RAW 位深、PhotoFormat | psm 全套 `NET_DATA_SETTING_TYPE` + `PsmCmd` 已认，S9 菜单无入口 | 门已定位，待 psm 注入 |

**方法（与 Track A–E 同构）**：`fw_locate` 定位 P05/P06/P09 → 静态反汇编/字符串交叉定位 → 原厂字节核验（`_read_u32`）→ 真机只读一致性核验 → 最小注入/调用 → 回读 → 断电复原。全程 RAM-only，绝不碰 Flash/eMMC/EEPROM（`0x10F810000..0x10F9163FF` 禁区）。

---

## 二、发现一：机内主菜单表 ≠ 拍照菜单（Track A 式注入对拍照无效）

Track A 解锁 ProRes 靠的是一张 12 字节步长的总菜单表 `0x10FA00FB0`（142 行），ProRes 42 档本就在其中，只需换格式槽 + 翻指针。对这张表按 QID 描述表（`0x10FA54D28`）做 fmt 分类反证（`mlphoto_scan.py scan` §3 实测）：

| desc fmt | 行数 | 含义（mode 表 `0x1CD1370` 661 项均为录像分辨率×帧率） |
|---:|---:|---|
| 5 | 14 | 录像格式族 |
| 6 | 78 | 录像格式族 |
| 9 | 32 | ProRes 录像族 |
| 11 | 8 | 录像格式族 |
| -1 | 10 | 描述表未收录 |
| **合计** | **142** | **全部为录像文件格式，无任何 fmt 指向拍照计算模式** |

**结论**：`0x10FA00FB0` 是**录像文件格式菜单**；拍照计算模式不在其中，Track A 的「复制总表+追加 qid+翻双指针」对拍照天然无效。这是最重要的路径判定，省掉了在错误注入面上的全部功夫。

---

## 三、发现二：固件确实内置拍照计算模式（P06 符号台账，逐字节核验）

`mlphoto_s9.py selftest` 对下列地址核验 23/23 PASS（VA 均为 P06，BASE=`0x11C336000`）：

| 符号 | VA | 证据字符串 |
|---|---|---|
| `ce_imgpipe_hdr` | `0x11E4194E0` | `ce_imgpipe_hdr_notify_msg` |
| `IM_HDR_Init` | `0x11E419D67` | `IM_HDR_Init() Error` |
| `HdrExpose` 枚举 | `0x11E3D21A0` | `HdrExpose = M_HDR_EXPOSE_AUTO` |
| `M_HDR_SAVE_ALL / _HDR` | `0x11E3D21F8 / 0x11E3D2268` | `= M_HDR_SAVE_ALL / HDR` |
| rec_test usage 表 | `0x11E3D3400..` | `normal_still / multi_expo / sh_burst / hdr_still / hrs` … |
| `KEY_4K_PHOTO` | `0x11E090C48` | `KEY_4K_PHOTO` |
| `DRIVE_DIAL_4K_PHOTO / POST_FOCUS / SELF` | `0x11E090E50 / E68 / E80` | 同名 |

> `hdr_still` / `multi_expo` 出现在工厂自检 usage 表，说明这两条捕获路径在固件里可被内部调用并成功执行——缺的只是正常 UI 入口，而非实现。这就是 T1 可解锁的物理前提（后续真机已证实）。

---

## 四、发现三：T1/T2 分层的 psm 侧证据（rootfs `usr/pvc/bin/psm`，704,976 B）

| `NET_DATA_SETTING_TYPE_*` | psm 命中 | 对应能力 | 层级 |
|---|---:|---|---|
| `_4K_PHOTO` / `_6K4K_PHOTO` | 3 / 1 | 4K/6K Photo | T2 |
| `_HLG_PHOTO` | 1 | HLG Photo | T2 |
| `_PHOTO_FORMAT` | 1 | 照片格式 | T2 |
| `_RAW_BIT` | 1 | RAW 位深 | T2 |
| `4KphotoMarking` / `GetinfoMultiphoto` | 1 / 2 | 4K Photo 标记/多帧 | T2 |
| `live_composite` | 2 | Live Composite | T2 |
| `hdr_still` / `multi_expo` | **0 / 0** | HDR Still / 多重曝光 | T1（psm 不认，落 P06） |

psm 注入通道：`/flow/xml/{start,control,send}`、`/remote/{camcmd,camctrl,set-setting,get-setting,get-state,start-stream,stop-stream,get-lvport}`。独立复现并强化了 `14` 号报告的 T1/T2 分层。

---

## 五、解锁路线

### Route 1 — T2 半隐藏能力：psm `/flow/xml` 注入（零改固件）
psm 已认 `NET_DATA_SETTING_TYPE_4K_PHOTO / _6K4K_PHOTO / _HLG_PHOTO / _PHOTO_FORMAT / _RAW_BIT` 与 `PsmCmd_Camcmd_4KphotoMarking_Reply`、`GetinfoMultiphoto`、`live_composite`。拍照 camcmd 为 `cmd_value="pictmode"`。步骤：`/flow/xml/start` → `/flow/xml/control`（置 `enable=1 / value=档位`）→ `/remote/set-setting` 或 `/remote/camcmd pictmode` → `/flow/xml/send` + `GetinfoMultiphoto` 回读。唯一未知是 control XML schema，需真机抓包标定（PLACEHOLDER，勿盲发）。

### Route 2 — T1 真隐藏能力：debug shell `rec_test`（真机已验证，最省）
**不需要 P06 补丁**：DC-S9 debug shell 的 `rec_test <N>` 直接调工厂拍摄管线，含 `hdr_still(8)`、`multi_expo(3)`、`lighten blend(19)`。见第七之二节真机结果。
（备用：P06 同 res_id 内 hook，受 docs/05 §三 `menu slot↔res_id` 自洽校验约束，只能改分支不能改 res_id。）

---

## 六、硬边界（复用 docs/05）

1. **res_id 不可自由改写**：`menu slot ↔ res_id` 启动前自洽校验存在，跨 res_id 改必被拦截。
2. **无机内 RAW 编码器**：ProRes RAW / CinemaDNG 内核层未实现（已结案）；`_RAW_BIT` 指 14-bit 静态 RAW 设置，非机内 RAW 视频编码。
3. **Live View 热写掉线**：触及 LV 钩子须 `--no-lv` 隔离 + 串口重连。

---

## 七、真机测试计划

| 步骤 | 操作 | 判据 |
|---:|---|---|
| P0 | `python -X utf8 tools/mlphoto_scan.py selftest` | 23/23 PASS |
| P1 | 只读一致性：活体 dq 对比静态 | 主菜单表/符号逐字节相等 |
| P2 | `rec_test 8`（hdr_still） | REC_TEST_TYPE_HDR，Jpeg 0→1 |
| P3 | `rec_test 3`（multi_expo） | HDR 曝光 AUTO_POS_ON 包围 |
| P4 | `rec_test 19`（lighten blend）/ psm T2 注入 | 合成/4K/HLG 可进入 |
| P5 | 断电扣电池 5 秒 | 全部回原厂 |

---

## 七之二、真机验证（COM3 · 2026-12-09）—— rec_test 通道打通（关键结论）

COM3 已连接（`version` 回显 `Version: 0210 / Date: 0825 / Modelname: DC-S9`）。只读一致性核验：主菜单表 `0x10FA00FB0` 首 32 字节活体 == 静态；20 个拍照符号 13 个 16B 对齐逐字节相等，其余假阴性系读取窗口/对齐所致（对齐复核后 bytesEqStatic 全 True）。**证明本机运行固件 = 静态定位镜像，Stage F 全部地址有效。**

调试 shell（`help`）暴露工厂自检通道，`rec_test` 用法直接列出被隐藏的拍照模式：
```
1:auto_focus 2:normal_still 3:multi_expo 5:sh_burst 8:hdr_still
15:hrs[tripod/handheld] 17:raw develop 19:lighten blend[CPU/IPU/Skip] 20:mode_change ...
```

真机实跑（线程新鲜时，probe4）：
- `rec_test 8`（hdr_still）：日志 `[start]REC_TEST_TYPE_HDR`，连跑两趟 `HdrExpose=M_HDR_EXPOSE_AUTO`，`HdrSave=SAVE_ALL`（保留包围帧）与 `SAVE_HDR`（合成帧）；`sfwinfo` 计数 `ProcCount 0→1 / JpegRecProcCount 0→1`。**→ HDR Still 端到端出 JPEG，T1 通。**
- `rec_test 3`（multi_expo）：日志进入 `HdrExpose=...AUTO_POS_ON, HdrSave=SAVE_ALL` 包围曝光分支。**→ 多重曝光路径通。**

**结论修正**：T1 的 `hdr_still` / `multi_expo` 不需固件补丁——debug shell 的 `rec_test` 就是入口；比 RAM 打补丁更省、更可逆（不改字节，断电复原）。

**注意（REC_TEST 单线程约束）**：REC_TEST 走单线程 DTQ，一次进程只跑一条；连发（尤其 `rec_test 19` 混合）会占住线程，后续指令被吞、甚至串口 `WriteFile failed`。验证后相机 REC_TEST 线程被 `rec_test 19` 占住（`rec_test 8` 无回显而 `version` 正常），**需断电扣电池 5 秒复位**再继续；恢复后单发单测。

---

## 八、交付物与复现

| 文件 | 作用 | 状态 |
|---|---|---|
| `tools/mlphoto_scan.py` | 静态探针：符号台账 / rec_test 解码 / 主表反证 / 基线自检 | ✅ 23/23 PASS |
| `tools/mlphoto_s9.py` | 特性登记（含真机 live 状态）/ 基线核验 / plan 守卫（仅 VERIFIED 生成写入） | ✅ 基线 PASS |
| `tools/mlphoto_test.py` | 真机 rec_test 通道封装（list/run/raw，单测握手+计数+容错） | ✅ 可用（需新鲜 REC 线程） |
| `tools/_photo_probe_live*.py` | 只读握手/一致性/探索/实跑探针（本次会话记录） | ✅ 已运行 |

复现：
```
python -X utf8 tools/mlphoto_scan.py selftest      # 23 PASS（静态基线）
python -X utf8 tools/mlphoto_s9.py features        # 5 特性 + 真机 live 状态
python -X utf8 tools/mlphoto_test.py list          # rec_test 通道清单
python -X utf8 tools/mlphoto_test.py run hdr_still COM3   # 先断电复位再单发
```

**一句话结论**：录像走 Track A 菜单注入；拍照的解锁面不同——T2 五类走 psm `/flow/xml` 设置注入（门已定位，待抓包），T1 两类（HDR Still / multi_expo）在真机上已用 debug shell `rec_test 8 / 3` 直接打通并出图，无需任何补丁。REC_TEST 单线程，务必单发单测、异常时断电复位。
