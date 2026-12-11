# 14-bit RAW 可行性深度研究（Track F / S9 静态 RE 阶段）

> 时间：2026-12-11　目标：判定 LUMIX DC-S9（FW 0210）能否在运行期解锁 14-bit 静态 RAW。
> 方法：固件静态反汇编（P05/P06/P09）+ 外部声明核实。真机串口实测暂缺（相机当前不在服务模式，无 COM 口）。

---

## 0. 结论先行

1. **不是硬件"不可能"。** S9 固件内**完整存在一条 14-bit 静态 RAW 路径**：全读出传感器模式 `STILL_NORMAL` + 位深 `14BIT` + 压缩 `COMPRESSED_DNG`，枚举与结构体字段都是活值。
2. **出厂跑 12-bit 的原因是读出模式选择，不是缺编码器。** S9 无机械快门 → 静态采集被默认塞进快速电子快门读出（`*_VPIX_SHORT` 一类）→ 只能到 12-bit。S5II 用机械快门、同传感器能出 14-bit；Sigma fp（同款 IMX410）已在 sensor-lab 实测 true 14-bit lossless DNG。
3. **解锁性质 = 配置反汇编 + 运行期补丁，不是改一个标量。** 要把拍照路径强制切到 `STILL_NORMAL / eStillFinalOutputRawBitSize=14BIT / ePpmWriteRawCompress=COMPRESSED_DNG`，并吞下慢读出代价（卷帘畸变/发热/连拍与闪光同步退化）。
4. **公开无人验证 S9 上 14-bit。** 上一轮对外部声明的核实：l-rumors 明确 S9 侧 "Magic Lumix" 仅"SD 卡开机执行代码"主张，*No verified public release；RAW prospective*。所谓"实现了 14-bit"的，是 Sigma fp，不是 S9。

---

## 1. 外部声明核实（谁真的做到了 14-bit）

- **Sigma fp（fpSup Sensor Lab）**：true 14-bit lossless DNG 实验，41 帧 @6048×4040 落 SD —— 真实开发者测试。fp 有机械快门与全像素慢读出，且同为 IMX410 家族。
- **LUMIX S9（Andrew Reid / "Magic Lumix"）**：仅主张"从 SD 卡开机执行代码"，未发布；l-rumors 汇总定性为 prospective（前瞻性/未落地）。
- **LUMIX S5II 说明书**：RAW 14-bit，仅连拍降 12-bit —— 机械快门路径 14-bit 的旁证。
- **S9 实测规格**：12-bit RAW（无机械快门，电子快门快速读出）。

→ 关键推论：**IMX410 传感器本身能出 14-bit；限制在机型固件的读取时序/位深选择。**

---

## 2. 固件静态证据

### 2.1 枚举收/发器（证明 14BIT / COMPRESSED_DNG 是活值，不是死代码）

P06 内有两组"字符串⇄枚举值"解析/打印函数，位于 **P06 code `0x11C38F3D0` / `0x11C38F550` / `0x11C38F610` / `0x11C38F6E0`** 一带。它们用 strcmp 把输入字符串匹配到枚举序号，并用 sprintf 把枚举值反打成字符串。

被引用的枚举字符串（P06 .rodata，实测实串）：

| VA | 字面量 |
|---|---|
| 0x11E075308 | COMP_56_25 |
| 0x11E075318 | COMP_62_50 |
| 0x11E075328 | FORMAT_420 |
| 0x11E075338 | FORMAT_422 |
| 0x11E075348 | FORMAT_Y_ONLY |
| 0x11E075358 | FORMAT_420_C_ONLY |
| 0x11E075370 | FORMAT_422_C_ONLY |
| 0x11E075388 | COMP_50_00 |
| 0x11E075398 | **COMPRESSED_DNG** |
| 0x11E0753a8 | COMP_75_00 |
| 0x11E0753b8 | **10BIT** |
| 0x11E0753c0 | **12BIT** |
| 0x11E0753c8 | **14BIT** |

> 意义：`14BIT` 与 `COMPRESSED_DNG` 都在这套固化参数词汇表里，且带双向解析 —— 它们是可被配置/序列化选择的值，不是残留字符串。

### 2.2 ccd_mon_out 结构体字段偏移（由 dump 函数反汇编精确导出）

CCD 监视器 dump 函数位于 **P06 code `0x11C842DF0`**（一个巨型 sprintf 序列），入参 x22 = `ccd_mon_out*`。其格式串指针表（literal pool）在 **P06 `0x11C8438A8`..**（[CCD_MON_OUT] 及各字段）。逐条 `ldr [x22,#off]` 解出字段偏移：

| 字段 | 结构体偏移（相对 ccd_mon_out 基址） | 类型 |
|---|---|---|
| bCcdrEnable | +0x00 | u8 |
| unMonImageId | +0x02 | u16 |
| bRawCaptured | +0x0a | u8 |
| bVrwCaptured | +0x0b | u8 |
| is_valid_raw_for_sh | +0x0f | u8 |
| **eStillSensorMode** | **+0x10** | int |
| **eStillFinalOutputRawBitSize** | **+0x14** | int |
| **ePpmWriteBitSize** | **+0x18** | int |
| **ePpmWriteRawCompress** | **+0x1c** | int |
| sPpmWriteYc.eFormat | +0x20 | int |
| sPpmWriteYc.eBitSize | +0x24 | int |
| sPpmWriteYc.eCompress | +0x28 | int |
| sMovieYcInfo.eFormat | +0x2c | int |
| sMovieYcInfo.eBitSize | +0x30 | int |
| sMovieYcInfo.eCompress | +0x34 | int |
| meta_data_id.video_frame | +0x94 | u32 |
| meta_data_id.af_frame | +0x98 | u32 |

> **sRawBitInfo 子结构基址 = ccd_mon_out + 0x10**（eStillSensorMode 即首字段）。
> 这 4 个偏移就是"读活体状态"和"找 setter"的两把钥匙：只要拿到 ccd_mon_out 全局指针，就能 dq 出 S9 实际用的 sensor mode / 位深 / 压缩格式，直接坐实阻断点。

### 2.3 SensorMode 枚举（为什么出厂是 12-bit）

P06 大枚举表（VA ~0x11E074E00–0x11E075700）列出 SensorMode：NONE, **STILL_NORMAL**, STILL_NORMAL_2, **STILL_VPIX_SHORT**, VIDEO_NORMAL, VIDEO_VPIX_SHORT(_2), VIDEO_MIX_*, VIDEO_STILL_*, STILL_BINNING, VIDEO_STILL_BINNING, POINT_2/4/8, AUTO。
- `STILL_NORMAL` = 全读出静态模式（可 14-bit）。
- `STILL_VPIX_SHORT` = 少行/快速读出（带宽受限 → 12-bit）。
- 传感器模式管理器串 `eSensorModeRequest / eSensorModeCurrent / eSensorModeNext` 在 P06 **0x11E3D0C98** 一带（同簇 rec_movie.c / rec_mov_eis.c）。

> 推断：S9 无机械快门，静态走快速电子快门读出（VPIX_SHORT 类），故 12-bit。要 14-bit 就得把它掰回 STILL_NORMAL 全读出。

### 2.4 测试代码旁证

`test_raw_bit.c` 在 P06 VA **0x11E3E81AC** 区；断言 `psRawBitInfo->ePpmWriteBitSize` / `ePpmWriteRawCompress`；用例覆盖 normal/hburst × raw/fine × **mecha/elec** —— 说明机械/电子快门两条路径的位深逻辑都在编译产物里。

---

## 3. 阻断链（修正版）

```
无机械快门 (硬件)
   └─> 静态采集默认选 快速电子快门读出 (VPIX_SHORT 类, 固件决策)
         └─> 读出带宽/时序只能承载 12-bit
               └─> eStillFinalOutputRawBitSize = 12BIT, ePpmWriteRawCompress 取 12bit 档
```
而"14-bit 能力"这条支线在固件里是**存在**的（STILL_NORMAL + 14BIT + COMPRESSED_DNG），只是没被 S9 的静态流程选中。

---

## 4. 解锁路线与验证难点

**路线（需要在服务模式 RAM 补丁 + 正常模式实拍验证）：**
1. 拿到 `ccd_mon_out` 全局指针 → dq 读 `+0x10 / +0x14 / +0x18 / +0x1c`，记录 S9 出厂基线（预期 sensor mode 属 VPIX_SHORT 类、bit=0x01(12BIT)、compress 非 DNG）。
2. 定位写这四个字段的"采集配置构建器"（搜索 `str wX,[base,#0x14]` 与 `[base,#0x18]/[#0x1c]` 成组写入点），回溯其输入（drive mode + 电子/机械快门判定）。
3. 计算把它掰到 `STILL_NORMAL / 14BIT(0x02) / COMPRESSED_DNG` 的补丁；离线逐字节校验后 RAM 写入。
4. 正常开机 + SD 卡 + 单张静态 capture，取 RW2 验 **BitsPerSample=14** 与可正常回放。

**验证难点（必须先认清）：**
- **服务模式不落盘**（sfwinfo: ProcCount/Jpeg/Raw/AllocatedStorageMediaCount 全 0，无注册存储介质）→ 串口侧无法产出 RAW 文件做端到端位深验证。串口只适合"读结构体 + 打补丁"。
- 端到端必须回**正常模式**用 SD 实拍；届时 capture 可能触发 USB 重枚举/重启（此前 B1 已记）。
- 14-bit 全读出带来卷帘畸变、发热、连拍与闪光同步退化，属物理代价，不是 bug。

---

## 5. 当前进度与未完成项

已完成（本轮）：
- 证明 14BIT / COMPRESSED_DNG 为活枚举（§2.1）。
- 反汇编导出 ccd_mon_out 关键字段偏移（§2.2），拿到"读活体 + 找 setter"的钥匙。
- 定位传感器模式管理器字符串簇与 test_raw_bit（§2.3/§2.4）。

未完成（需真机/继续 RE）：
- `ccd_mon_out` 全局指针地址（dump 函数 0x11C842DF0 的直接 BL 调用点未在 P05/P06/P09 静态命中，可能经表调用/内联；需运行时或用其它锚点定位）。
- 采集配置构建器（写 +0x14/+0x18/+0x1c 的函数）尚未定位。
- 真机基线读取与补丁实测（相机当前无 COM 口）。

---

## 6. 与既有资料的界面

- 前序 docs/16–25、30 的 rec_test/HRS/HDR 侧结论不变；本文只处理"静态 RAW 位深"。
- 推翻旧判断：早期"无 14bit pack → 不可能"的结论作废（那只针对 ISP 通用 pack 枚举，未覆盖 COMPRESSED_DNG 压缩 RAW 这条支线）。

---

## 附：关键地址速查

| 项 | 地址 |
|---|---|
| 枚举解析函数簇 | P06 0x11C38F3D0 / 0x11C38F550 / 0x11C38F610 / 0x11C38F6E0 |
| CCD dump 函数 | P06 0x11C842DF0 |
| dump 格式串指针表 | P06 0x11C8438A8.. |
| eStillSensorMode | ccd_mon_out+0x10 |
| eStillFinalOutputRawBitSize | ccd_mon_out+0x14 |
| ePpmWriteBitSize | ccd_mon_out+0x18 |
| ePpmWriteRawCompress | ccd_mon_out+0x1c |
| SensorMode 管理器串 | P06 0x11E3D0C98 |
| test_raw_bit.c | P06 0x11E3E81AC |
| 14BIT 串 | P06 0x11E0753C8 |
| COMPRESSED_DNG 串 | P06 0x11E075398 |

---

## 7. 补充证据（2026-12-11 继续深挖）

### 7.1 枚举名字指针数组（P06 .rodata literal pool，值→名按索引）

| 起始 VA | 内容（按 index 递增） | 含义 |
|---|---|---|
| 0x11E074D50 | RGGB / GRBG / BGGR / GBRG | Bayer 排列，index 0..3 |
| **0x11E074D70** | **8BIT / 10BIT / 12BIT / 14BIT / 16BIT** | BitSize 枚举 index 0..4 → **14BIT=3、12BIT=2、10BIT=1、8BIT=0、16BIT=4** |
| 0x11E074D98.. | OFF / ON / COMP_50_00 / RCM / **COMPRESSED_DNG** / COMP_62_50 / COMP_75_00 / FORMAT_420 / FORMAT_422 / FORMAT_Y_ONLY / FORMAT_420_C_ONLY / FORMAT_422_C_ONLY … | 压缩/格式枚举名表（COMPRESSED_DNG 在其中） |

> 打补丁时位深字段要写"枚举数值"而非 12/14 字面量：**要 14-bit 就把 eStillFinalOutputRawBitSize / ePpmWriteBitSize 写成 3**（12-bit 是 2、10-bit 是 1）。压缩字段若要无损 DNG，写 COMPRESSED_DNG 对应值（在本表范围内，需用 setter 反查确认确切基数）。

### 7.2 CCDMO 监视器描述符（读活体的现成入口）

- 描述符项在 **P06 0x11C84B7A0**：{ id 0x116386850, fn 0x11C842DD0, tag 'CCDMO', 0 }。
- sprint 函数 prologue 在 **P06 0x11C842DD0**：stp x19..; mov x22,x0; mov x20,x1; mov w21,w2; mov x19,x3 → 签名 `sprint(ccd_mon_out* x0, char* buf x1, int sz w2, int* outlen x3)`。确认 **x0 = ccd_mon_out 基址**，与 §2.2 字段偏移互相印证（eStillSensorMode=+0x10 …）。
- 意义：CCDMO 是"CCD monitor dump"的命名监视器项；框架会传入活体 ccd_mon_out 指针。**若控制台暴露 monitor/监视器 dump 命令，就能直接打印 sRawBitInfo 实时值**——不用自己找全局指针即可读到 S9 出厂基线（sensor mode / 位深 / 压缩格式）。

### 7.3 由此更新的下一步

1. 服务模式 help 里筛 mon/monitor/ccd/dump 相关命令；命中就 CCDMO dump 读基线。
2. 无命令则用 §2.2 偏移对 RAM 定点扫描 ccd_mon_out（判据：+0x00∈{0,1}、+0x10∈[0,13]、+0x14∈[0,4]、+0x18∈[0,4]、+0x1c∈[0,8]、+0x20∈[0,4] 同时成立）。
3. 拿到基线后，沿 setter 寻找把 +0x14/+0x18/+0x1c 写成 12-bit 默认值的分支，算补丁。

### 7.4 监视器描述符族（P06，32B 记录 {id,fn,tagptr,field3}）

| VA | fn | tag | 名称 |
|---|---|---|---|
| 0x11C84B6B8 | 0x11C843DC0 | 0x11E075400 | ISPPM |
| **0x11C84B7A0** | **0x11C842DD0** | **0x11E0753F0** | **CCDMO（读 sRawBitInfo）** |
| 0x11C84B870 | 0x11C843AB0 | 0x11E0753F8 | CCDRE |
| 0x11CA50A90 | 0x11CA52DE0 | 0x11E0B7BA0 | HMRAW |
| 0x11CC0F4F0 | 0x11CC0F1D0 | 0x11E3D8BD8 | STLPM |
| 0x11CC203E8 | 0x11CC1C1B0 | 0x11E3DE2D8 | IPUPM |
| 0x11D3386A0 | 0x11D3372A0 | 0x11E576FC8 | PERTD |

说明：`CCDMO`/`CCDRE`/`ISPPM` 的 field3(第4 qword)=0，不是运行时 ctx 指针；ctx 由监视器框架另行传入。故"读活体"首选控制台 monitor dump 命令，其次按 §2.2 偏移做 RAM 签名扫描。详见 docs/31。

---

## §8 上游决策定位（2026-12-11 补，推翻 §5 的 cmp #3 判定）

详见 docs/34_14bit上游决策_静态定位_TrackF.md。三条修正：

1. **0x11C496210 的 `cmp w0,#3` 不是封顶点。** 它判的是全局 u8 配置 W（BitSize 枚举 0..4），语义为「W==14BIT(3) 则走 ctx+0x1d4 规格分支」。把 cmp #3 改 #4 只会让 14BIT 与 16BIT 串扰。
2. **写出器是完整的。** 枚举有 14BIT@3、压缩有 COMPRESSED_DNG@4、tag 258 有专门的 14-bit 取值分支 —— 它一直在等 W=3，只是 S9 出厂 W 恒为 2。
3. **只需改 P06。** P09 tag 258 命中 0 次（完全不写 BitsPerSample），P05 只有一套缺 257/277 的极简写手。

新增权威字段表（dump 函数 0x11C842DD0 反汇编）：ccd_mon_out +0x10 eStillSensorMode / +0x14 eStillFinalOutputRawBitSize / +0x18 ePpmWriteBitSize / +0x1c ePpmWriteRawCompress / +0x20..+0x28 sPpmWriteYc / +0x2c..+0x34 sMovieYcInfo。

全局配置槽 0x11C49A2E00（对象内 +0x5C0 有 39 处 ldr 引用）；全分区对该页的 store 仅 4 处且都不在 0x5C0 → **W 不是 P06 自己写的**，需上机读活体或用 mailbox 追踪。
