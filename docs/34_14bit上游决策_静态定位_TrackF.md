# 14-bit RAW 上游决策：静态定位（TrackF）

日期：2026-12-11
分区：P06 `分区06_压缩主程序LZ4解压_compress_pr_unpacked.bin`（36,127,440 B，base 0x11C336000）

---

## 0. 结论摘要

1. **"改 cmp #3 就解封 14-bit" 的判断作废。** 0x11C496210 的 `cmp w0,#3` 判的是全局 u8 配置（BitSize 枚举 0..4）；语义是"配置 == 14BIT(3) 则走 ldrsb ctx+0x1d4 那条 16-bit 规格分支"。改它只会让 14BIT 与 16BIT 串扰。
2. **14-bit 只需改 P06 一处。** P09 完全不写 BitsPerSample（tag 258 命中 0 次），P05 只一套极简写手且缺 257/277。
3. **位深值来自 `ccd_mon_out.sRawBitInfo`，不是写死常量。** dump 函数 0x11C842DD0 给出权威字段偏移表。
4. **写该字段的函数未定位。** `str w,[x,#0x14]` 在 P06 有 1625 处、`str w,[x,#0x10]` 605 处；monitor 描述符 0x11C84B7A0 的 qword 字面量全分区 0 命中（运行时构造）。此项必须上机。

---

## 1. tag 258（BitsPerSample）完整实现

```
0x11c4961e0  ldr  x3,[x19,#0x5a0]        ; ctx
0x11c4961f4  ldrb w0,[x3,#0x1d4]         ; ctx+0x1d4 规格字节
0x11c4961fc  ldrb w1,[x3,#4]             ; ctx+4 标志
0x11c496200  tbz  w1,#0 → 0x11c496464    ; bit0==0 走短路径
0x11c496204  adrp x0,0x11c49a000
0x11c496208  ldr  x0,[x0,#0x2e00]        ; 全局配置对象指针（槽 0x11C49A2E00）
0x11c49620c  ldrb w0,[x0,#0]             ; W = BitSize 枚举 0..4
0x11c496210  cmp  w0,#3                  ; ← 之前误读成封顶点
0x11c496214  b.ne → 0x11c496464          ; W != 14BIT 跳过 0x1d4 规格
0x11c496218  tbnz w?,#2 → 0x11c496380    ; W==14BIT 且 bit2 → 16BIT 兜底
0x11c49622c  mov  w0,#4 ; b 0x11c496250
0x11c496380  mov  w0,#4
```

**为什么 S9 从没输出 14-bit DNG：** 写出器并不拒绝 14-bit（枚举有 14BIT、压缩有 COMPRESSED_DNG、这段代码就是给 14-bit 准备的）；问题是全局配置 W 从不为 3。W=2（12BIT）时整段跳过。

**正确的动手位置：** 上游把 W 写 3，并保证 ctx+0x1d4 有 14-bit 规格。改 `cmp` 无效。

---

## 2. ccd_mon_out 权威字段表（从 dump 函数 0x11C842DD0 反汇编提取）

| 偏移 | 字段 | 格式 |
|---|---|---|
| +0x00 | bCcdrEnable | %s |
| +0x02 | unMonImageId | %hu |
| +0x04 | unMonRawYcpInfoId | %hu |
| +0x06 | unMonRawYcpInfoId_CamCtrl | %hu |
| +0x0a | bRawCaptured | %s |
| +0x0b | bVrwCaptured | %s |
| +0x0f | is_valid_raw_for_sh | %s |
| **+0x10** | **sRawBitInfo.eStillSensorMode** | %d |
| **+0x14** | **sRawBitInfo.eStillFinalOutputRawBitSize** | %d |
| **+0x18** | **sRawBitInfo.ePpmWriteBitSize** | %d |
| **+0x1c** | **sRawBitInfo.ePpmWriteRawCompress** | %d |
| +0x20 | sRawBitInfo.sPpmWriteYc.eFormat | %d |
| +0x24 | sRawBitInfo.sPpmWriteYc.eBitSize | %d |
| +0x28 | sRawBitInfo.sPpmWriteYc.eCompress | %d |
| +0x2c | sMovieYcInfo.eFormat | %d |
| +0x30 | sMovieYcInfo.eBitSize | %d |
| +0x34 | sMovieYcInfo.eCompress | %d |
| +0x94 | meta_data_id.video_frame | %u |
| +0x98 | meta_data_id.af_frame | %u |

格式串表 0x11C8438A8 起（30 项 qword）→ 0x11E075408 / 0x11E075418 / 0x11E075440 …

---

## 3. 全局配置槽的访问分布

槽位 0x11C49A5C0（`adrp 0x11c49a000 + ldr x,[x,#0x2e00]` 即 0x11C49A2E00，末尾 0x5C0 是对象内偏移）：

| 槽 | 引用点数 | 说明 |
|---|---|---|
| +0x5C0 | **39 处 ldr** | 主配置字段，全在 0x11C496xxx–0x11C499xxx（TIFF 写出器模块内）|
| +0x5A0 | 2 处 ldr | ctx 基址 |
| +0x5A8 | 1 处 ldr | ctx 副基址 |
| +0x5B0 / +0x5B8 | 各 3 处 | 暂存区 |
| +0x5C8 | 1 处 | 副配置 |

**关键：全分区对 0x11C49AXXX 的 store 只有 4 处**（0x11C49A654 strb / 0x11C49AB00 str / 0x11C49AB60 str / 0x11C49AB6C str），且都不在 0x5C0 这个槽上。说明 W 不是由 P06 自己写的 —— 要么来自另一层间接指针，要么由 psm 通过 mailbox 下发。

---

## 4. TIFF 三区对齐

| 分区 | tag 256 | 257 | **258** | 259 | 277 |
|---|---|---|---|---|---|
| P05 | 2 | 0 | **1** | 1 | 0 |
| P06 | 73 | 23 | **19** | 2 | 3 |
| P09 | 13 | 14 | **0** | 7 | 0 |

结论：**只动 P06**。P09 无 BitsPerSample 写手，不可能位深不一致。

---

## 5. 上机验证清单（静态已到头）

| 步 | 动作 | 判据 |
|---|---|---|
| 1 | `dq 0x11C49A2E00 8` | 非零指针，指向配置对象 |
| 2 | 沿该指针读首字节 | 期望 2（12BIT）|
| 3 | `dq` ccd_mon_out，读 +0x10/+0x14/+0x18/+0x1c | 期望 SensorMode=3(STILL_VPIX_SHORT)、RawBitSize=2 |
| 4 | 拍一张 RW2，exiftool 看 BitsPerSample | 当前必为 12 |
| 5 | 写 W=3 再拍一张 | 变 14 即链通 |

**第 5 步风险：** W 是全局配置，置 3 会影响所有图像路径（含视频）。必须 RAM-only、断电复原。

---

## 6. 仍未解决

- **谁写 W**：0x11C49A5C0 槽的 store 全分区 0 命中 → 非 P06 直写。
- **ctx+0x1d4 谁生成**：0x11C842DD0 的调用点也是 0（monitor 描述符间接调用）。
- **test_raw_bit.c 是编译进来的测试桩**：0x11E3E8000 页 adrp 命中 0，未链接进生产路径。

---

## 7. 一句话

14-bit 写出链**存在且完整**，阻断点在上游全局配置 W，不在写出器；只需改 P06。静态到此为止，剩下两步必须上机：读 W 的实际值、试写 W=3 看端到端。
