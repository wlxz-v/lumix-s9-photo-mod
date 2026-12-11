# 31 · 14-bit RAW 真机读取准备（TrackF）

> 目的：等相机进入服务模式（COM3 / HJ Shell）后，用最少命令读到 `ccd_mon_out` 的出厂基线（sensor mode / 位深 / 压缩），再顺藤定位把它写成 12-bit 的 setter，产出补丁草案。本文件是**上机前**的准备工作与跑动手册。

## 0. 前置

- 相机已在服务模式，Windows 出现 `COM3`（`mlconsole.list_ports()` 可见；脚本里 `python mlccdmo_read.py ports` 自检）。
- 串口 115200 8N1；本机只读，不需要退出 FlClash（COM 不走网络）。
- **每条命令前先发 2 次空行同步**（工具内建 `sync()`），否则上一条残留读取会吃掉首字符。

## 1. 工具

`tools/mlccdmo_read.py`（新增，selftest 通过）。复用 `lumix-s9-mod/tools` 的 `mlconsole`(串口) 与 `mlprores`(dq/eq)。

子命令：
- `ports`：列 COM 口。
- `help`：跑 `help`，过滤 `mon/ccd/dump/dbg/diag/mem/raw/bit/sensor/isp` 关键词，全文存 `tmp/console_help.txt`。
- `try-mon`：对 14 个 monitor/dump 候选命令（mon、monitor、mon_list、mondump、ccdmon、ccd_mon、dump_mon、moninfo…）逐个只读试探，标 INVALID/resp/empty。
- `desc`：读 CCDMO 监视器描述符（`0x11C84B7A0`，32B），核 `fn==0x11C842DD0`、`tag==0x11E0753F0('CCDMO')`，并打印 field3。
- `follow`：读描述符后把 field3 当指针尝试解码（field3=0 时直接提示走 scan/try-mon）。
- `read <base>`：按 §2.2 偏移解码给定基址的 `ccd_mon_out`（含位深名、signature_ok）。
- `dump <base> [n]`：通用 16 进制 dump（默认 64B）。
- `scan <base> <size>`：对区间做 `ccd_mon_out` 签名扫描（排除全零页），每命中解码。
- `selftest`：离线自检，无需相机。

## 2. 三条路线（优先级从高到低）

**路线 A（首选）— 控制台 monitor dump 命令**
`python mlccdmo_read.py help` → 看有没有 `mon/monitor/ccd/dump` 类命令；再 `python mlccdmo_read.py try-mon`。若某命令能打印监视器块，直接得到 CCDMO 的实时 `sRawBitInfo`，**不用找全局指针**。

**路线 B — 描述符 follow（多为验证用途）**
`python mlccdmo_read.py desc` / `follow`。作用：验证运行时 VA 与静态一致（`fn`/`tag` 必须对得上）。注意 **CCDMO 描述符的 field3 在文件里是 0**，ISPPM/CCDRE 也是 0 —— 它不是 ctx 指针，所以 follow 一般拿不到 `ccd_mon_out`，只作一致性核对。

**路线 C（兜底）— 签名扫描**
`python mlccdmo_read.py scan <base> <size>`。判据（排除全零页）：`b[+0x00]∈{0,1}`；`+0x14,+0x18∈[1,4]`（10~16bit，排除 8bit 全零）；`+0x10∈[0,13]`；`+0x1c∈[0,8]`；`+0x20∈[0,12]`；`b[+0x0a]/[+0x0b]/[+0x0f]∈{0,1}`。命中后 `read <base>` 解码。区间先从 ISP/图像管线常驻数据区试（如 0x11E0…、0x11E4…附近的 RAM 数据段），没有再用 `dump` 探。

## 3. 静态证据：监视器描述符族（本轮新挖，P06）

32B 记录 `{id, fn, tagptr, field3}`，成组分布在 P06 literal pool：

| 描述符 VA | fn | tag | 名称 |
|---|---|---|---|
| 0x11C84B6B8 | 0x11C843DC0 | 0x11E075400 | ISPPM |
| **0x11C84B7A0** | **0x11C842DD0** | **0x11E0753F0** | **CCDMO**（读 sRawBitInfo）|
| 0x11C84B870 | 0x11C843AB0 | 0x11E0753F8 | CCDRE |
| 0x11CA50A90 | 0x11CA52DE0 | 0x11E0B7BA0 | HMRAW |
| 0x11CC0F4F0 | 0x11CC0F1D0 | 0x11E3D8BD8 | STLPM |
| 0x11CC203E8 | 0x11CC1C1B0 | 0x11E3DE2D8 | IPUPM |
| 0x11D3386A0 | 0x11D3372A0 | 0x11E576FC8 | PERTD |
| 0x11D367B18/… | — | — | VIFPVL0/E0/T0/Y0（VIF 像素校验族）|

`CCDMO.fn=0x11C842DD0` 的 prologue：`mov x22,x0; mov x20,x1; mov w21,w2; mov x19,x3` → 签名 `sprint(ccd_mon_out* x0, char* buf, int sz, int* len)`，x0 即 `ccd_mon_out`。field3(第 4 qword)=0，说明 ctx 不在描述符里，由监视器框架另行传入（故路线 B 仅核对）。

## 4. 出厂基线期望（12-bit）

`eStillSensorMode=0(STILL_NORMAL 或快速读出)`, `eStillFinalOutputRawBitSize=2(12BIT)`, `ePpmWriteBitSize=2(12BIT)`, `ePpmWriteRawCompress` 视压缩档（`COMPRESSED_DNG` 在枚举表 0x11E074D98 段）。位深枚举：`8BIT=0/10BIT=1/12BIT=2/14BIT=3/16BIT=4` —— **要 14-bit 目标值就是 3**。

## 5. 拿到基线后的动作

1. 以 `ccd_mon_out` 基址和 `+0x14/+0x18/+0x1c` 为锚，静态反查写这三处的 setter（不要再做"同偏移暴力簇扫"，上次 129 簇全误报）。
2. 找"12-bit 分支"：即把 +0x14/+0x18 写成 `2` 的代码路径，以及决定 `eStillSensorMode` 走 `STILL_NORMAL` 还是 `VPIX_SHORT` 的分支。
3. 补丁形态：把默认 12-bit 分支改成 14-bit（`eStillFinalOutputRawBitSize=3`、`ePpmWriteBitSize=3`），压缩档切 `COMPRESSED_DNG`；必要时强制 `STILL_NORMAL`。

## 6. 红线

- 本工具**只读**，不含 `eq` 写入路径。任何写入前先在 `lumix-s9-mod` 的 patch 流程里做逐字节 preflight + 回读校验。
- 不碰 EEPROM 禁区 `0x10F810000..0x10F9163FF`。
- 服务模式无存储介质（sfwinfo 全 0），拍照测试需退出服务模式正常开机。
