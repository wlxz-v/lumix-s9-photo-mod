# 全量已扫出功能 · 实现路径 × 难度分级（低 → 高）

汇总对象：本项目在 DC-S9/MC8259 FW0210 上扫出的**全部**隐藏/半隐藏能力——拍照计算族、录像格式族、传感器族、持久化族。
难度分级：★=零改动即可用；★★=现成工具/脚本即可；★★★=需外部条件或值域发现；★★★★=需抓包证实或新补丁开发；★★★★★=系统级高风险；✗=已证伪不投入。
证据基线：全部 TYPE/符号/端点均为 psm/P05/P06/P09 二进制实串（docs/18/19 + 复核记录 R1-R3）；录像档位以真机 PASS 台账为准（README S0b-S13）。

## 总览表（按难度升序）

| # | 能力 | 实现路径 | 难度 | 现状 | 关键锚点 |
|---|---|---|---|---|---|
| 1 | HRS 高分辨率位移（三脚架/手持，合成 RAW） | A 菜单原生 | ★ | 可用 | drivemode=hrs; hrs_quality=raw/raw_fine; hrs_handheld; hrs_wait_time; hrs_pictsize |
| 2 | 包围曝光/焦点/WB/画幅（3/5/7 张×1/3~1EV） | A 菜单原生 | ★ | 可用 | bracket; bracket_exposure_step; bracket_focus_step 1-10; *_sequence; *_shoot_type |
| 3 | PhotoStyle 30 档（HLG/VLog/RT-LUT/custom1-10） | A 菜单原生 | ★ | 可用 | photostyle=…; hlg/hlg_full/vlog/rt_lut/custom* |
| 4 | 定时自拍/间隔/预连拍 | A 菜单原生 | ★ | 可用 | selftimer_customset; stopmotion_interval; burst_sh1_pre |
| 5 | 10/15/20 分钟录制时限关闭 | A 菜单原生 | ★ | FW0210 原生自带 | 菜单项 0x711B @ 0x116529B8D=0 |
| 6 | HRS 脚本化（psm 驱动） | B psm 注入 | ★★ | 配方就绪 | recipe hrs_composite; HRS_QUALITY/HRS_PICTSIZE |
| 7 | RAW / RAW+JPEG / RAW 位深 | B psm 注入 | ★★ | 配方就绪 | PHOTO_FORMAT; RAW_BIT(14bit 静态) |
| 8 | HLG Photo | B psm 注入 | ★★ | 配方就绪 | HLG_PHOTO; 搭配 PhotoStyle=hlg |
| 9 | 4K Photo（连拍抓帧） | B psm 注入 | ★★ | 配方就绪 | 4K_PHOTO; 4K_PHOTO_ASPECT; 4KphotoMarking |
| 10 | 6K/4K Photo（18MP 抓帧） | B psm 注入 | ★★ | 配方就绪 | 6K4K_PHOTO |
| 11 | HDR Still（经生产包围设置） | B psm 注入 | ★★ | 配方就绪(升级) | DRIVE_MODE=bracket + BRACKET_HDR=on + BRACKET_TYPE=hdr；对应 P06 ce_imgpipe_hdr 引擎 |
| 12 | 多重曝光（经生产包围设置） | B psm 注入 | ★★ | 配方就绪(升级) | AUTO_BRACKET + BRACKET_EXPOSURE=on + STEP/SHOOT_TYPE |
| 13 | 4K Photo Loop / 4KCROP / 抓帧连拍速度 | B psm 注入 | ★★☆ | 配方候选 | 4K_PHOTO_LOOP_REC; 4KCROP; PHOTO_SIZE_BURST_SPEED |
| 14 | ProRes 422/HQ 42 档 + All-I 43 档(至 800M) 原生菜单 | D RAM补丁(现成) | ★★ | 真机 PASS | S0b: 0x10F9FEF20; 0x11C99E7D0/7F8; 0x11F0ED7FC; 菜单双指针→0x11E5B4000 |
| 15 | 真 0% NR & 0% 锐化 | D RAM补丁(现成) | ★★ | 真机 PASS | S1: 28 点/11 ISP 阶段（mlnr0_v2） |
| 16 | 6K/4K CinemaScope（5952×2512 / 4096×1728 等） | D RAM补丁(现成) | ★★ | 真机 PASS | S2-S5: 传感器 LUT 0x11E3CD960 + ISP 裁切 0x11E3D78E0 + VCL 0x11EE172AC |
| 17 | 3K Open Gate（2976×1984 / 2880×1920） | D RAM补丁(现成) | ★★ | 真机 PASS | S6/S7: drv=0x08 2×2 Binning 12-bit |
| 18 | 全幅 HFR 100/120p 五档 | D RAM补丁(现成) | ★★ | 真机 PASS | S8-S12: drv=0x06/0x17/0x09 + slot50 0x11E3CDA28 + 自定义时序 hmax/vmax/ws5 |
| 19 | 2K OG 60p（1920×1280@48/50/60p） | D RAM补丁(现成) | ★★☆ | 编译过，待实拍 | S13（与 S6/S7 同构 110 qword） |
| 20 | HDMI RAW 外录（配外录机） | C 外部直试 | ★★★ | 菜单含 12 个 hdmi_raw_mov qid，机型放行未证 | 零固件改动；接 Atomos/Shogun 类直接试；证据=HIDDEN_FEATURES §7 |
| 21 | S&Q 高速/慢速录像脚本化 | B psm 注入 | ★★★ | 菜单已暴露 slow_quick(11 档)；psm HISPEEDREC 值域待发现 | NET_DATA_SETTING_TYPE_HISPEEDREC/HISPEEDRECMODE |
| 22 | 预录/间歇拍摄脚本化 | B psm 注入 | ★★★ | 菜单已暴露 pre-burst；psm PRE_REC/INTERMITTENCAPTURE 待值域 | camcmd intermittentstart/stop 实串 |
| 23 | Live Composite 触发 | C 抓包证实 | ★★★★ | 仅状态键已见；触发通道未证实 | live_composite_ready/start(状态键簇)；合成内核=P06 lighten blend 0x11E3D3760 |
| 24 | 自定义 allmenu XML 推送（跨机型菜单面） | C psm XML | ★★★★ | 通道在(/flow/xml/start,control,send)；res_id 自洽风险 | psm 内嵌 26 条 menuxml 路径/23 机型码 |
| 25 | 4K-1:1（4096×4096）/ DCI-2K（2048×1080） | C psm XML/D 补丁 | ★★★★ | 模式表行存在(res24×25 条/res23×50 条)；跨 res 入口历史上硬失败 | res_id 自洽校验；菜单 cmd_value 改写推送待验证 |
| 26 | HDR Still 直开（绕过 psm） | E RAM补丁(待开发) | ★★★★ | 引擎全活，缺 UI 入口 | M_HDR_EXPOSE_AUTO@0x11E3D21B4; M_HDR_SAVE_ALL/HDR@0x11E3D21FA/0x11E3D226A |
| 27 | multi_expo 直开（绕过 psm） | E RAM补丁(待开发) | ★★★★ | rec_test 3 已证路径活 | usage 3:multi_expo@0x11E3D3540；SAVE_ALL 包围行为 |
| 28 | H.264 4:2:2 试验档 x422（10 档） | E RAM补丁(实验) | ★★★★ | 未实测，默认会冻机 | experimental_422_untested/（色度硬约束见 README） |
| 29 | 低帧率/超慢快门实验档 | E RAM补丁(实验) | ★★★★ | 未实测 | mlmode_s9_lowfps_exp |
| 30 | 传感器新读出几何/进阶时序 | E RAM补丁(待开发) | ★★★★☆ | drv 表 0x11E3CD960 多模式在册；2×2 合并配方已标定 | drv=0x01/0x06/0x08/0x09/0x0C/0x17 + 0x11E3F5910 时序 |
| 31 | eMMC 持久化（开机自动补丁） | F 系统级 | ★★★★★ | 工具已建(mls9emmcd/mls9keep)，高风险未建议 | 7 步 install 链 + bootdeposit + S9KEEP.DAT |
| 32 | UPD 改包 + 原厂刷写器（Luminol 式） | F 系统级 | ★★★★★ | 研究方向 A；前置=逆向 ECDSA RAM 开关 | 55 分区 AES key 已知；S9 updater 检查点未逆向 |
| 33 | rootfs 菜单文件替换 | F 系统级 | ★★★★★ | 需 eMMC 写入面 | /etc/menuxml/MC8259_allmenu.xml |
| 34 | 机内 ProRes RAW / CDNG | ✗ 证伪 | ✗ | 编码器/内核未实现（门后无房间） | 52 条 codec=10 全部门禁满足仍冻帧；RAW_DNG=0MB |
| 35 | 6K ProRes | ✗ 证伪 | ✗ | 模式表无此行 | 661 表 ProRes 只覆盖 res 7/9/11/12/19/22/23/24/30 |
| 36 | 6K 照片（>24MP 静态） | ✗ 证伪 | ✗ | 照片侧上限 24MP | pictsize 最大 24m；hrs_pictsize 仅 xl/ll |
| 37 | 跨 res_id 强改入口 | ✗ 证伪 | ✗ | menu slot↔res_id 启动前自洽拦截 | 提示『请关闭相机重新打开』 |

## 按路径分节说明

### 路径 A · 菜单原生（★，零改动）
S9 菜单 XML(MC8259_allmenu.xml, 934 item)逐项无 enable/visible/condition 门控属性，以上能力机身菜单直接可设。优先把 HRS+合成 RAW 与包围族用熟，这是唯一『今天就能拍』的一档。

### 路径 B · psm 设置层注入（★★~★★★，零固件写，需 NCM）
全部走 /cam.cgi?mode=setsetting&… + camcmd capture，断电复原。8 条主配方见 docs/19（selftest 8/8 PASS）；Loop/Crop/BurstSpeed 三个附加 TYPE 已证实存在，作为配方扩展。S&Q 与预录类：菜单已暴露，psm 注入只带来『脚本化/自动化』价值，值域待 capability 发现。纪律：值必须来自 capability；回读 FAIL 即停。

### 路径 C · 外部直试 / 抓包证实后（★★★~★★★★）
HDMI RAW 外录是唯一『可能不改动就白捡』的录像侧隐藏功能：菜单 12 个 hdmi_raw_mov qid 已在，接外录机直接试。Live Composite 与自定义菜单 XML 推送都卡在同一个前置——抓到真实报文/schema；抓包方法见 docs/21 第 6 步。4K-1:1 与 DCI-2K 的模式表行真实存在，但入口必须跨 res_id（历史硬失败），只能走菜单 cmd_value 推送路线并接受自洽校验风险，列为最后评估项。

### 路径 D · RAM-only 补丁（现成工具，★★）
S0b-S12 十四档已真机 PASS（ffprobe+几何量化验收），是本项目最成熟资产；S13 已编译待实拍。复用零开发成本，只需按 docs/03 操作纪律执行（--no-lv、切画质重载、PAL 制式等）。

### 路径 E · RAM-only 补丁（待开发，★★★★）
HDR 直开与 multi_expo 直开的离线下一步已明确：反汇编三个枚举(M_HDR_EXPOSE_AUTO/SAVE_ALL/SAVE_HDR)在正常拍摄流程的消费点(adrp/add xref)，找 HdrSave/HdrExpose 写入指令，评估 RAM 补丁强制合成。x422/低帧率实验档工具已在仓，风险自担。传感器几何扩展以已标定的 2×2/3×3 配方为基线继续。

### 路径 F · 系统级（★★★★★，不建议现在做）
eMMC 持久化与 UPD 改包都有设计文档（docs/10-15），但把不可逆风险转嫁给厂商刷写器的前提（S9 ECDSA RAM 开关逆向）未完成。rootfs 替换同属此类。只有当 RAM-only 路线全部穷尽且确有开机自动需求时才启动。

### 路径 ✗ · 已证伪（不投入）
docs/05 结案：机内 ProRes RAW/CDNG（编码器缺失）、6K ProRes（表内无）、6K 照片（24MP 上限）、跨 res_id 强改（自洽拦截）。避免重复消耗。

## 研究备用（不计难度，暂不投入）
- VPMN 神经网络 7 模型 10.1MB + CEVA-XM6 检测管线（分区 32-36/47-53）：人物/动物/眼部检测的扩展面。
- 分区 37 pzm_data：一张 640×480 JPEG（EOI@53275），用途未知。
- OSD 叠加（分区 25/26）、WiFi 信息（27）：界面/联网定制面。
- psm 共享机型类型（DECK_MODE/BALANCE_SHOT/WIPE_*/SUBCAMERA/PINP/TALLY/RTSP 等）：HC/HX 摄像机族共用 psm，S9 未必实现，值域发现阶段一并确认。