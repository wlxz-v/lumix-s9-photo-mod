# 32 · 拍照侧隐藏能力的同路径激活研究（TrackF）

> 问题：除 14-bit RAW 之外，之前探到的那些拍照能力，能否用「同一套路径」激活？
> 结论：能，而且不止一条。固件里有一整套**拍照参数结构体 + evm 事件名↔事件号表**，与 ccd_mon_out/sRawBitInfo 是同一范式。多数拍照能力就是某个结构体里的一个枚举值，或一个拨盘事件号。本文把入口全部列出并按落地难度分级。

## 0. 结论先行

14-bit RAW 走的范式（定位参数结构体 + setter，在 RAM 里改枚举值）**不是特例**。至少以下拍照能力共享它，或更轻（事件注入）：
- **拨盘档位 DRIVE_DIAL**：单一枚举 {0..8}，写一个值就切模式（HRS=8 / 4K Photo=5 / Post Focus=6 / Self=3 / Interval=4 / Burst2=7 / Burst=0 / Single=2）。
- **HRS 手持高分辨率**：drive=8 + 结构体成员 sHrsRecRawPrm.eHrsRecRawKind + 整套 sfw HRS 管线（sfw_front_processing_seq_hrs.c / HRSPM / HMRAW 监视器）。
- **传感器读出 / HFR / 位深**：sDriveInfo（eSensorMode / eCcdMode / eSyncMode / ulSyncOutFps）—— 与 ccd_mon_out 并列的读出配置。
- **拍照记录参数**：rec_prm（unPictSize / unImageID / isp_iq_prm.seq_type）。
- **PhotoStyle 创意滤镜**：filter_prm（MorningGlow / RoughMonochrome / SilkyMonochrome … 的 bFilterOn/unContrast）。
- **4K / 6K Photo**：另有 RCP_MODE_*_STILL 编码管线（8K/6.5K/5.7K/4.3K/4K/3.2K/2.8K STILL 2CORE）。
- **P/A/S/M 模式转盘**：S9 出厂 IA 化，但固件 MODE_DIAL_P/A/S/M 枚举齐全（11/16/17/18）—— 属可补的隐藏档位。

## 1. 三条同路径（按落地难度）

**路径 A — 事件注入（最轻）**：固件 evm_mente.c 里有一张事件名↔事件号表（P06 0x11E090810 起）。KEY_* / DRIVE_DIAL_* 都是事件号。若服务控制台能 post 事件（key/drive/evt 类命令），直接切档，**不用改任何结构体**。

**路径 B — 结构体补丁（与 14bit 完全同）**：定位 param 结构体在 RAM 的实例 + setter，改枚举值。候选结构体见 §4。

**路径 C — 管线模式强选**：4K/6K Photo 的 RCP_MODE_*_STILL 强选，等价于用视频管线出静态帧（4K Photo 本就是「视频抽帧」）。

## 2. 能力 × 激活入口矩阵

| 能力 | 固件证据 (P06 VA) | 同路径入口 | 难度 | 备注 |
|---|---|---|---|---|
| 14-bit RAW | ccd_mon_out.sRawBitInfo 0x11E0755FB | B: ePpmWriteBitSize=3, eStillFinalOutputRawBitSize=3, 压缩=COMPRESSED_DNG | ★★★★ | 正在做 |
| HRS 手持高分辨率 | DRIVE_DIAL_HIGHRESOSHOT id=8; sHrsRecRawPrm 0x11E3DE2BE; HRSPM; sfw_front_processing_seq_hrs.c | A: drive=8 / B: eHrsRecRawKind | ★★★ | 管线在，拨盘可能被隐藏 |
| 4K Photo | DRIVE_DIAL_4K_PHOTO id=5; RCP_MODE_3840x2160_HEVC_420_STILL 0x11D53FE98 | A: drive=5 / C: RCP STILL | ★★ | 视频抽帧 |
| 6K/6.5K Photo | RCP_MODE_6496x4320_HEVC_420_STILL_2CORE 0x11D53FD80 | C: RCP 强选 | ★★★ | 高分辨率抽帧 |
| Post Focus | DRIVE_DIAL_POST_FOCUS id=6 | A: drive=6 | ★★ | 先拍后对焦 |
| Self shot | DRIVE_DIAL_SELF id=3 | A: drive=3 | ★ | |
| Interval 间隔拍摄 | DRIVE_DIAL_INTERVAL id=4 | A: drive=4 | ★ | 菜单已部分有 |
| Burst2 (H/L) | DRIVE_DIAL_BURST2 id=7 | A: drive=7 | ★ | |
| 传感器读出/HFR/全读出 | sDriveInfo 0x11E08870E (eSensorMode/eCcdMode/eSyncMode/ulSyncOutFps) | B | ★★★★ | 决定 VPIX_SHORT vs 全读出 |
| PhotoStyle 创意滤镜 | filter_prm 0x11E3DEB01 | B | ★★★ | 30 种滤镜数据在固件 |
| 记录参数 PictSize/Quality | rec_prm 0x11E3E1095 (unPictSize/unImageID/isp_iq_prm) | B | ★★ | |
| P/A/S/M 模式 | MODE_DIAL_P/A/S/M id 11/16/17/18 | A/B | ★★★★ | S9 出厂无 P/A/S/M |
| HDR / multi_expo / Live Composite | rec_test 8/3/19 仅空壳或 invalid；未见 cfg 结构体锚点 | 待深挖 | ★★★★★ | 需继续定位 |
| HLG Photo | psm 侧 HLG_PHOTO(用户态串)，固件分区未落 | psm 注入 | ★★ | 走 HTTP 注入 |

## 3. DRIVE_DIAL 拨盘枚举（硬数据）

| 值 | 名称 |
|---|---|
| 0 | DRIVE_DIAL_BURST |
| 2 | DRIVE_DIAL_SINGLE |
| 3 | DRIVE_DIAL_SELF |
| 4 | DRIVE_DIAL_INTERVAL |
| 5 | DRIVE_DIAL_4K_PHOTO |
| 6 | DRIVE_DIAL_POST_FOCUS |
| 7 | DRIVE_DIAL_BURST2 |
| 8 | DRIVE_DIAL_HIGHRESOSHOT (HRS) |

（1 空档，疑似 BRACKET；待补。）写这一个枚举值即切整个拍照模式。

模式转盘 MODE_DIAL 枚举（可补 PASM）：CREATIVE_CONTROL=9, P=11, MOVIE=13, A=16, S=17, M=18, SCENE=19, IA=22, CUSTOM_1/2/3=23/24/26, PANORAMA=30。

## 4. 参数结构体锚点（硬数据，可写字段）

- **ccd_mon_out.sRawBitInfo** @ 格式串 0x11E0755FB：eStillSensorMode / eStillFinalOutputRawBitSize / ePpmWriteBitSize / ePpmWriteRawCompress（+ sPpmWriteYc.* / sMovieYcInfo.*）。
- **sDriveInfo** @ 0x11E08870E：ulSyncOutFps / eSensorMode / eCcdMode / eSyncMode / eLcdMode / eAdrKizu / eFlicker / bFo…（RECMODEDATA_DRVINFO_GetSensorDriveMode 填充）。这是读出模式/帧率/闪烁的总闸。
- **sHrsRecRawPrm.eHrsRecRawKind** @ 0x11E3DE2BE：HRS raw 种类；同区还有 sFirstRecRawPrm；IPUPM / HRSPM 监视器打印；对应 sfw_front_processing_seq_hrs.c 与 sfw_FrontMulRecWoFilter_ProcessForImageCorrectionAndSendRaw。
- **rec_prm** @ 0x11E3E1095：unImageID / unPictSize / add_surplus_mode / isp_iq_prm.seq_type / isp_iq_prm.stage / isp_iq_prm.index.async_param。
- **filter_prm** @ 0x11E3DEB01：sMorningGlowInfo.unPictSize / sRoughMonochromeInfo.bFilterOn,unContrast / sSilkyMonochromeInfo.bFilterOn …（PhotoStyle 衍生滤镜）。

## 5. 监视器族（读活体用，与 CCDMO 同框架）

P06 监视器描述符（32B {id,fn,tagptr,field3}）：**ISPPM** 0x11C84B6B8、**CCDMO** 0x11C84B7A0、**CCDRE** 0x11C84B870、**HMRAW** 0x11CA50A90、**STLPM** 0x11CC0F4F0、**IPUPM** 0x11CC203E8、**PERTD** 0x11D3386A0。
其中 IPUPM 打印 sHrsRecRawPrm（HRS），STLPM/CCDMO 打印 still/CCD 参数，HMRAW 疑似 High-res Multi RAW（HRS 专用）。**它们在服务模式下的读取方式和 CCDMO 一样：monitor dump 命令 + 签名扫描。**

## 6. 工具

- tools/mlphoto_caps_map.py events|structs|all —— 从固件**重新生成**上面的驱动枚举表与结构体字段锚点（可复核，不是硬编码）。
- tools/mlccdmo_read.py keys / try-event —— 活体：keys 打印驱动枚举，try-event 在服务模式探测 key/drive/evt/mode 类命令。
- 建议先跑 help + try-event；有事件命令就 A 路径直接切档，没有再走 B/C。

## 7. 上机执行顺序（与 14bit 合流）

1. 服务模式 `help` + `try-event` → 若有 post/key/drive 类命令，试探 `drive=8`(HRS) / `5`(4K) / `6`(PostFocus)。
2. 无命令则按 §4 锚点用 `scan`/`read` 定位 sDriveInfo / ccd_mon_out 活体基线，改枚举。
3. 4K/6K Photo 用 RCP_MODE_*_STILL 强选作独立路（不依赖拨盘）。
4. 一律先只读拿基线，再小步改、每步回读，断电即复原。

## 8. 红线

- 结构体补丁全部 RAM-only、可断电复原；不写 EEPROM 禁区 0x10F810000..0x10F9163FF。
- 服务模式无存储介质，抽帧/拍照验证需退出服务模式正常开机。
- 事件注入若触发真实拍照/写卡，先在无卡或测试卡上做。

## 9. 核实修正（docs/33）：HRS 与创意滤镜为原生，非隐藏
- HRS：S9 菜单(menuset model=S9) Drive Mode 含 menu_item_id_drivemode_hrs『High Resolution Shot』+ HRS 设置子菜单；psm HRS_* 全套；FnButtonSetting + fn_button/getlist → 可挂 Fn 键切换。**原生，非解锁项。**
- 创意滤镜：PhotoStyle rt_lut + custom_lut1..10 + psm 整套 LUT 子系统(/lut/*, LUT_SETTING/PREVIEW/USAGE/DISPLAY, lut_vlog/lut_arrilog)。**LUT 按钮原生切换，非解锁项。**
- 真正仍需补丁的隐藏项：14-bit RAW(ccd_mon_out.sRawBitInfo)、传感器读出/HFR(sDriveInfo)、HDR/multi_expo/LiveComposite。
详见证 docs/33_核实_HRS快捷键与LUT创意滤镜_TrackF.md。
