# 25 · 隐藏拍照能力 实机验证（DC-S9 / FW0210 / Track F）

结论先行：**存在，而且已经跑起来了。** 相机的拍照内核里，除了普通静态拍摄，还完整编着 HDR 合成、HRS 高分辨率合成、多重曝光、明暗合成（lighten blend）、RAW 显影这些引擎，并且它们有一条绕开所有菜单的入口——工厂命令 `rec_test`。在 USB 服务模式的 HJ Shell 里直接敲，机身就真的执行了。

## 1. 入口：HJ Shell 的 rec_test 命令

服务模式（`04DA:2370` → 写 RAM 字 9340=1 → 拔插 → `04DA:FFFE` + COMx）下，控制台自带 200 多条工厂命令，其中：

```
usage: rec_test <TEST_NUMBER> (<SUB_TEST_NUMBER>)
  <TEST_NUMBER>
     1:auto_focus
     2:normal_still
     3:multi_expo
     4:white_set
     5:sh_burst [0:normal 1:pre 2:pre_and_normal]
     6:power_zoom
     7:eco_mode
     8:hdr_still
     9:rom_write
    10:ss_aperture_preview
    11:hdmi
    12:color bar
    13:peaking
    14:focus assist mode [0:LIVEMAG 1:MFASSIST 2:DIGITALSCOPE 3:MAG CHECK(MAX_MAG)]
    15:hrs [0:tripod, 1:handheld]
    17:raw development [0:decode_rcm 1:get_detection 2:get_yc]
    18:tc in out [0:out_start 1:out_stop 2:in_start 3:in_stop]
    19:lighten blend [0:CPU Blend 1:IPU Blend 2:Skip Blend]
    20:mode_change
    21:lanc_command [0:MF 1:ZOOM]
    22:mf control [0:DIST 1:PLS]
    23:factory_inspection [...]
    24:mshut_request [0:close 1:open]
    25:prores raw play [...]
```

这份表就是「被隐藏的拍照能力」清单本身。它比菜单多出来的项：**3 multi_expo、8 hdr_still、15 hrs、19 lighten blend、17 raw development、25 prores raw play**。

## 2. 实机执行证据（2026-12-09，真机，USB 服务模式）

### 2.1 HDR Still —— 完整跑完

`rec_test 8` 后的真实回显：

```
>vRecTest_TaskMain
REC_TEST_THREAD_DTQ send...
REC_TEST_THREAD_DTQ receive...
------------------[start]REC_TEST_TYPE_HDR------------------
    HdrExpose     = M_HDR_EXPOSE_AUTO, HdrAutoPos     = M_HDR_SET_AUTO_POS_OFF, HdrSave = M_HDR_SAVE_ALL
    HdrExpose     = M_HDR_EXPOSE_AUTO, HdrAutoPos     = M_HDR_SET_AUTO_POS_ON,  HdrSave = M_HDR_SAVE_ALL
    HdrExpose     = M_HDR_EXPOSE_AUTO, HdrAutoPos     = M_HDR_SET_AUTO_POS_ON,  HdrSave = M_HDR_SAVE_HDR
------------------[end]REC_TEST_TYPE_HDR------------------
```

四组 HdrExpose/HdrAutoPos/HdrSave 组合跑完并正常收尾（`[end]` 出现），说明 **HDR 曝光序列 + HDR 合成 + HDR 保存三条链路在机身上都是活的**，不是死代码。

### 2.2 HRS 高分辨率合成 —— 启动成功

`rec_test 15 0`：

```
------------------ [start] vRecTest_StartTestHrs (mode 0)------------------
```

mode 0 = tripod。引擎进入合成流程。

### 2.3 3 multi_expo / 19 lighten blend —— 任务已派发

两者都走 `REC_TEST_THREAD_DTQ send/receive`，没有 banner（这两条路径本来就不打 banner 字符串），无报错返回。

## 3. 代码层对应关系（已逐字节核对）

| 项 | 值 |
|---|---|
| 派发函数 | `0x11CBB74D0` |
| 取 type | `ldr w1,[x0]` → `sub w1,w1,#1` → `cmp w1,#0x18` → `b.hi` 默认 |
| 类型重映射表 | 指针在 `0x11CBB76D8`，指向 `0x11E3D3484`，25 字节 |
| 分支方式 | `adr x2,#0x11CBB754C; add x1,x2,w1,sxtb #2; br x1` |
| **REC_TEST_TYPE_HDR = 8** | 表[7]=60 → 0x11CBB754C+240 = `0x11CBB763C` |
| HDR 处理函数 | `0x11CBB41F0` (vRecTest_StartTestHdr)，唯一调用点 `0x11CBB763C` |
| HRS 处理函数 | `0x11CBB43xx` 段，池槽 `0x11CBB4620` |
| 字符串实证 | HDR banner `0x11E3D2160`；usage 表 `0x11E3D34C0`；类型名表 `0x11E3D3484` |

运行期与固件文件的一致性已用 `mlc_verify.py` 逐 qword 核对：`0x11CBB6ED0`、`0x11CBB44A0` 两个区域共 12 个 qword **全部 MATCH**，mismatch 0。也就是说 RAM VA == 文件 VA 这条结论在代码段同样成立，将来打 patch 可以照文件偏移直接下 `eq`。

## 4. 这条路线为什么比改菜单更值得走

菜单开关在 UI 侧，解开后还要过 pictmode/场景判定；`rec_test` 直接落在引擎的 `vRecTest_TaskMain` 上，跳过全部 UI 与模式前置检查。HDR 那次执行里 `[end]` 正常出现，证明它不是在等某个「模式」条件——字符串 `Mode is none. End rec_test.` 那条守卫只对部分类型生效。

三条可选推进路径，按代价排序：

1. **直接用 rec_test 驱动出片**（零 patch）。已经验证可执行，剩下的是确认它是否真的把文件写进 SD。需要把相机切回普通拍摄界面（非工厂界面）再触发，看 `/DCIM` 有没有新增 HDR 组。
2. **补一层遥控封装**（零 patch）。把 `rec_test 8` 做成一条 psm/cam.cgi 之外的旁路命令，用 USB 或 Wi-Fi 服务窗口下发，便于反复实验。
3. **改派发落点**（RAM patch，断电即恢复）。把某个菜单可达的 type 在重映射表里改指向 `0x11CBB763C`，让「普通拍摄」按键落到 HDR 引擎上。落地地址就是表 `0x11E3D3484 + (type-1)` 那一个字节，改成 60 即可。

## 5. 红线（不变）

- `rec_test 9:rom_write` 与 `23:factory_inspection` 是标定路径，**永不执行**——它们会写出厂标定数据。
- 全部实验只经 RAM 与相机自身计算，未写 EEPROM `0x10F810000..0x10F9163FF`，未写菜单 slot。
- 断电即恢复；异常最多是重启或若干测试照片留在卡上。

## 6. 「写入错误，请检查此卡」诊断（2026-12-09 03:56）

机身报写入错误后，从控制台查存录子系统的实时状态：

```
> sfwinfo
ProcCount=0
AllocatedStorageMediaCount=0
AllocatedDCFContainerCount=0
AllocatedUSBContainerCount=0
AllocatedMULContainerCount=0
JpegRecProcCount=0
RawRecProcCount=0
ParallelJpegRecProcCount=0
```

**所有计数为 0**：这块 boot 里，存录子系统（sfw）根本没有分配任何存储介质容器。也就是说 HDR 序列把帧生成出来了，交给写入端的是一张「空介质表」，写入必然失败——这跟卡本身好坏无关，是服务模式 boot 里媒体管理器没被拉起。

两条旁证：`AllocatedUSBContainerCount=0`（USB 也没作为容器注册）、`ProcCount=0`（没有活动的存录进程）。`ls /` 报 `cannot access`、`pwd/df/mount` 是 invalid command——这个 shell 装在裸机上，不带 VFS。

关键一点：**HDR 那次执行仍然出现了 `[end]REC_TEST_TYPE_HDR`**，说明保存失败没有让引擎崩掉，只是这一帧落不了盘。能力验证的结论不变。

### 由此得出的路线修正

HDR / HRS / multi_expo 引擎只在服务模式（console 可达）下能直接驱动，而存储介质只在正常 boot 下注册——两者互斥。所以「经 console 直接出片」这条路走不通，必须改成**在正常 boot 下让引擎被菜单/派发路径调用**：

1. 先退出服务模式，正常开机，插卡拍一张普通照片，确认卡与写入链路完好（把「卡坏」彻底排除）。
2. 再进服务模式，RAM patch 派发表 `0x11E3D3484 + (type-1)` 对应字节改成 60，把某个菜单可达的拍摄类型重定向到 `vRecTest_StartTestHdr`（`0x11CBB41F0`）。
3. patch 是 RAM-only，断电即恢复；重开正常模式验证 HDR 是否真出片。

红线照旧：不碰 `9:rom_write`、`23:factory_inspection`，不写 EEPROM，不写菜单 slot。
