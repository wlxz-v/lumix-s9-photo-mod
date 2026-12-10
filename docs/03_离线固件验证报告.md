# 隐藏拍照能力 · 离线固件验证报告 (Track F / Offline)

机型 DC-S9 / MC8259 / FW 0210。日期 2026-12-09。目的：不接相机，仅凭静态固件镜像，逐项核验被隐藏的拍照能力是否真正实现、以及各自是否存在稳定触发通路。

## 0. 结论摘要

- 全部隐藏拍照能力在 P06 固件中**确为真实代码**（非空壳）：HDR 引擎、传感器 HDR 寄存器块、rec_test 自检分发器与各测试函数、用法表均为可定位的实串/实函数。
- rec_test 自检通道**不是稳定通路**：真机表现为不落盘(sfwinfo ProcCount/Jpeg/Raw 恒 0)、触发 USB-CDC 重枚举与相机重启、DTQ 命令积压。它是产线自检，不是拍摄入口，应从真机方案中剔除。
- 按触发通道把能力分成三类：①菜单原生(无需改动)；②psm 注入族(零改固件，需相机切 USB-NCM)；③仅 P06 固件补丁(psm 无入口)。

## 1. 验证方法与可信度

- 静态镜像 = P05 分区05_主程序_program.bin(46,923,776B, VA基址 0x10F925E00)、P06 分区06_压缩主程序LZ4解压_compress_pr_unpacked.bin(36,127,440B, 0x11C336000)、P09 分区09_启动后3副本_postboot3_r.bin(8,257,536B, 0x11ECF6000)；psm = rootfs 根B/usr/pvc/bin/psm(704,976B)。
- 此前已证运行固件与静态镜像逐字节一致(菜单表/符号抽样)，故本报告地址即为运行期地址。
- 所有字符串均以二进制 find 直接命中原始偏移，VA = 分区基址 + 偏移，无推断成分。

## 2. rec_test 自检分发器 (P06)

| 符号 | 文件偏移 | VA | 说明 |
|---|---|---|---|
| vRecTest_TaskMain | 0x209DA70 | 0x11E3D3A70 | 自检主循环任务 |
| REC_TEST_THREAD_DTQ (send/receive) | 0x209DA88 / 0x209DAA8 | 0x11E3D3A88 / 0x11E3D3AA8 | DTQ 发送/接收(命令队列) |
| vRecTest_StartTestNormalStill | 0x209D378 | 0x11E3D3378 | 普通静态照测试入口 |
| vRecTest_StartTestHrs | 0x209C390 | 0x11E3D2390 | HRS 高分辨率位移合成测试入口 |
| vRecTest_StartTestMshutRequest | 0x209C598 | 0x11E3D2598 | 机械快门请求测试 |
| vRecTest_StartTestModeChange | 0x209C538 | 0x11E3D2538 | 模式切换测试 |
| [start] single/burst mode test (%s()) | 0x209D39A | 0x11E3D339A | 单张/连拍/镜头延时三种测试驱动打印 |

rec_test 完整用法表为固件内实串，位于 P06 VA **0x11E3D34C0**：

    usage: rec_test <TEST_NUMBER> (<SUB_TEST_NUMBER>)
      1:auto_focus  2:normal_still  3:multi_expo  4:white_set  5:sh_burst[0:normal/1:pre/2:pre_and_normal]  6:power_zoom  7:eco_mode  8:hdr_still  9:rom_write  10:ss_aperture_preview  11:hdmi  12:color bar  13:peaking  14:focus assist mode  15:hrs[0:tripod/1:handheld]  17:raw development  18:tc in out  19:lighten blend[0:CPU/1:IPU/2:Skip]  20:mode_change  21:lanc  22:mf control  23:factory_inspection

→ multi_expo(3) / hdr_still(8) / hrs(15) / lighten blend(19, 即加算合成 = Live Composite 核心) 均为固件正式自检项。

## 3. HDR 静态引擎 (P06)

| 符号/串 | 文件偏移 | VA | 次数 |
|---|---|---|---|
| ce_imgpipe_hdr_notify_msg | 0x20E34E0 | 0x11E4194E0 | 6 串簇 |
| IM_HDR_Init() Error | 0x20E3D67 | 0x11E419D67 | 18 |
| HdrExpose 枚举块 | 0x209C1A4 | 0x11E3D21A4 | 4 |
| M_HDR_EXPOSE_AUTO | 0x209C1B4 | 0x11E3D21B4 | 4 |
| M_HDR_SET_AUTO_POS_ON / OFF | 0x209C2B8 / 0x209C1D8 | 0x11E3D22B8 / 0x11E3D21D8 | 2 / 2 |
| M_HDR_SAVE_ALL | 0x209C1FA | 0x11E3D21FA | 2 |
| M_HDR_SAVE_HDR | 0x209C26A | 0x11E3D226A | 2 |
| 传感器 HDR 寄存器 FSHDRDCTL/HDRDCTL | 0x21B071F/0x21B0721 | 0x11E4E671F/0x11E4E6721 | 7 |
| SEN.FSHD* 寄存器族 | 0x21F41BF | 0x11E52A1BF | 129 |

结论：HDR Still 的图像管线(ce_imgpipe_hdr)、初始化(IM_HDR_Init)、曝光/保存枚举(HdrExpose 四态、M_HDR_SAVE_ALL/HDR)与传感器 HDR 寄存器写入全部真实存在。真机 rec_test 8 打印的四态顺序与枚举完全吻合，证明这条链路在运行固件里是活的。

## 4. 能力 × 通路 矩阵

| 能力 | 菜单原生 | psm 字符串 | P06/P05 证据 | 稳定通路判定 |
|---|---|---|---|---|
| HRS 高分辨率位移(三脚架/手持) | 是(drivemode=hrs, hrs_quality=raw/raw_fine) | - | vRecTest_StartTestHrs 0x11E3D2390; usage 15:hrs | **稳定·直接用**（无需补丁） |
| 4K/6K Photo | 否 | NET_DATA_SETTING_TYPE_4K_PHOTO / _6K4K_PHOTO / _ASPECT / _LOOP_REC | P05 4K_PHOTO/4KphotoMarking | **psm 注入**（零改固件，需 NCM） |
| HLG Photo | 否(菜单仅 PhotoStyle=hlg) | NET_DATA_SETTING_TYPE_HLG_PHOTO | 光样式 hlg/hlg_full 菜单项 | **psm 注入**（需 NCM） |
| Live Composite | 否 | live_composite_ready / live_composite_start | P06 lighten blend 原语 0x11E3D3760 | **psm 注入**（需 NCM） |
| RAW 位深 / PhotoFormat | 否 | NET_DATA_SETTING_TYPE_RAW_BIT / _PHOTO_FORMAT | - | **psm 注入**（需 NCM） |
| HDR Still | 否 | **无**(psm 不认) | 见第 3 节(引擎全) | **仅 P06 补丁**（psm 无入口） |
| 多重曝光 multi_expo | 否 | **无** | HdrSave=SAVE_ALL 包围行为 + usage 3:multi_expo 0x11E3D3540 | **仅 P06 补丁**（psm 无入口） |

## 5. 为什么不能靠 rec_test 拍真片

- 真机(sfwinfo)在 rec_test 8/2 全程 ProcCount=JpegRecProcCount=RawRecProcCount=0、AllocatedStorageMediaCount=0 → 管线空跑，不产生文件。
- 触发 capture 时 USB-CDC 从 USBSER000 重枚举为 USBSER001，WriteFile 中途报 OSError，相机频繁重启(用户实测)。
- 快速连发多测试导致异步日志滞后一条、DTQ 队列积压。
- rec_test 是产线自检(rom_write/factory_inspection 同列)，不是拍摄入口。**真机方案剔除 rec_test。**

## 6. 推荐的稳定路径与下一步（均可离线推进）

1) HRS：菜单 drivemode=hrs 直接拍(三脚架合成 RAW / 手持)，立即可用，零风险。
2) psm 注入族(4K/6K Photo、HLG、Live Composite、RAW bit、PhotoFormat)：换相机到 USB-NCM 网络模式后，向 psm 的 /flow/xml/control 与 /remote/set-setting 投递对应 NET_DATA_SETTING_TYPE_* + PsmCmd；离线先把 payload 模板与端点封包写好，不碰相机。
3) HDR Still / multi_expo：psm 无入口，需 P06 固件补丁。下一步离线工作 = 反汇编 M_HDR_EXPOSE_AUTO(0x11E3D21B4)/M_HDR_SAVE_ALL(0x11E3D21FA)/M_HDR_SAVE_HDR(0x11E3D226A) 三个枚举在正常拍摄流程中的消费点(adrp/add xref)，定位 HdrSave/HdrExpose 的写入点，评估是否有 RAM-only 补丁能在正常拍摄时强制 SAVE_ALL/SAVE_HDR。

## 7. 证据附录（机器可读）

同目录 tmp/offline_photo_evidence.json 收录以上全部 (token, part, offset, VA) 与 usage 表原文。

---
*本报告全部为静态镜像证据；未对相机做任何写入。*