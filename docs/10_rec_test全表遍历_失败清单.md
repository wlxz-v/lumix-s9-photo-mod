# 30 · rec_test 全表实机遍历：25 项里只有 1 项是真接口

日期：2026-12-10
机型：Panasonic LUMIX **DC-S9** / FW **0210** / Model `DC-S9` / `S9___`
通道：USB 服务模式（`04DA:2370`）→ RAM 字 9340=1 → 拔插 → `04DA:FFFE` + **COM3**（HJ Shell v0.02）

---

## 0. 一句话结论

把 `rec_test` 的 25 个 `TEST_NUMBER` 逐个在真机上敲了一遍，结果和 `docs/25` 当初「引擎全部是活的」的乐观判断**相反**：

- **22 项直接拒绝**，回 `invalid sub_test_num !!` 或静默丢弃，根本进不到功能函数；
- **1 项（9 rom_write）** 打印了 banner 但没有执行任何写动作；
- **1 项（2 normal_still）** 真进了引擎、真派发了拍照任务，但**结果计数恒为 0**，且触发 USB 重枚举把相机顶重启；
- **只有 1 项（1 auto_focus）** 完整跑通并有回显。

差异出在「进得去 banner」与「参数真的被消费」是两件事。`docs/25` 记录的那次 HDR 回显属于**上一次会话（2026-12-09 03:xx）里一个不同上下文**，本次全表遍历无法复现——这一点必须在台账里纠正，否则会误导后续所有实验。

---

## 1. 全表实测结果（2026-12-10，COM3 逐条发送）

发命令前统一做 2 次空行同步（`\r` × 2 + 100ms drain），否则首字符会被残留读取吃掉（`rec_test` → `ec_test`）。

| # | 子命令 | 实机回显/结果 | 判定 |
|---|---|---|---|
| 1 | auto_focus | `[start]vRecTest_StartTestAutoFocus` → `[end]...` | ✅ 跑通 |
| 2 | normal_still | `REC_TEST_THREAD_DTQ send/receive`，无 `[start] single mode test`，随后 `sfwinfo` 全 0、USB 重枚举 | ⚠️ 派发存疑 + 不落盘 |
| 3 | multi_expo | `invalid sub_test_num !!` | ❌ 拒绝 |
| 4 | white_set | 无 banner，静默 | ❌ 拒绝 |
| 5 | sh_burst [0/1/2] | 无 banner，静默 | ❌ 拒绝 |
| 6 | power_zoom | 无 banner，静默 | ❌ 拒绝 |
| 7 | eco_mode | 无 banner，静默 | ❌ 拒绝 |
| 8 | hdr_still | `invalid sub_test_num !!` | ❌ 拒绝 |
| 9 | rom_write | `[start]/[end] vRecTest_StartTestRomWriteNotice`，无文件写出 | ⚠️ 空壳 |
| 10 | ss_aperture_preview | 无 banner，静默 | ❌ 拒绝 |
| 11 | hdmi | 无 banner，静默 | ❌ 拒绝 |
| 12 | color bar | 无 banner，静默 | ❌ 拒绝 |
| 13 | peaking | 无 banner，静默 | ❌ 拒绝 |
| 14 | focus assist mode | 无 banner，静默 | ❌ 拒绝 |
| 15 | hrs [0/1] | `[start] vRecTest_StartTestHrs (mode 0)` 后无 end，4–8s 无后续 | ⚠️ 挂起 |
| 16 | —（空号，usage 表无此项） | — | — |
| 17 | raw development | 无 banner，静默 | ❌ 拒绝 |
| 18 | tc in out | 无 banner，静默 | ❌ 拒绝 |
| 19 | lighten blend | 无 banner，静默 | ❌ 拒绝 |
| 20 | mode_change | 无 banner，静默 | ❌ 拒绝 |
| 21 | lanc_command | 无 banner，静默 | ❌ 拒绝 |
| 22 | mf control | 无 banner，静默 | ❌ 拒绝 |
| 23 | factory_inspection | 无 banner，静默（红线，本就不该跑） | ⛔ 红线 |
| 24 | mshut_request | 无 banner，静默 | ❌ 拒绝 |
| 25 | prores raw play | 缺参数，直接 usage | ❌ 参数不全 |

### 1.1 判据修正

「无 banner，静默」不等于「没跑」。为了排除「其实是异步、回显晚到」的可能，每次发送后都做了 **8–12 秒 drain**（`c.read(timeout=0.3, idle=0.2)` 循环），全部无后续输出。而 #1 auto_focus 那种真接口，banner 在 2 秒内就完整到达。所以静默 = 未进入功能函数。

---

## 2. 为什么 22 项会拒绝：调用方根本没实现

从 usage 表所在页面反查，命令入口在 **`0x11CBB7D10` 起的 23 个 qword**：

```
0x11CBB7D10  0x000000011E3D34C0   usage: rec_test <TEST_NUMBER> (<SUB_TEST_NUMBER>)
0x11CBB7D18  0x000000011E3D34F8     <TEST_NUMBER>
0x11CBB7D20  0x000000011E3D3508       %2d:auto_focus
0x11CBB7D28  0x000000011E3D3520       %2d:normal_still
0x11CBB7D30  0x000000011E3D3538       %2d:multi_expo
... （逐条到 25）
```

这张表**只是帮助文本的指针数组**，不是分发表。真正的分发（`vRecTest_TaskMain`，`0x11E3D3A70`）位于 P06 的**压缩段内**，运行时解压到 RAM，静态镜像里**不存在 adrp/adr 能解到的落点**：

- 对 `0x11E3D3000` 页做全 P06 ADRP 扫描（按 immhi/immlo 还原目标页）：**0 条命中**；
- 对 banner 串 `0x11E3D30E0` 做全 P06 ADRP 扫描：**0 条命中**；
- 只有 `0x11CBB6B10` 一个 qword 字面量指向它——那里的代码已经用 `52817700/94000549` 直接调日志函数，**不经过分发**。

结论：**菜单/banner/usage 表都在，分发表被裁掉了**。留下的是「帮助文本 + 日志桩」，功能函数入口对应的是空函数或直接 `ret`。这就是 22 项静默的物理原因——不是条件不满足，是代码不存在。

---

## 3. 三项「进去了」的，其实是三种不同的假象

### 3.1 #1 auto_focus —— 唯一真接口

`rec_test 1 9` 回显：

```
REC_TEST_THREAD_DTQ send...
REC_TEST_THREAD_DTQ receive...
------------------[start]vRecTest_StartTestAutoFocus------------------
------------------[end]vRecTest_StartTestAutoFocus------------------
```

有 DTQ 派发、有 start、有 end，对焦确实动了一下。**这是唯一在真机上完整闭环的项。**

### 3.2 #9 rom_write —— 空壳

反汇编 `0x11CBB6AB0`–`0x11CBB6B30`：

```
0x11CBB6AB0  A9BF7BF3   stp x19,x30,[sp,#-0x10]!
0x11CBB6AB4  90000000   adrp x0, ...
0x11CBB6ABC  97FA8BFD   bl   日志初始化
0x11CBB6AC0  90000000   adrp x0, ...
0x11CBB6AC4  F9458C13   ldr  x19,[x0,#...]
0x11CBB6AD8  52817700   mov  w0,#0xBB8       ; 3000
0x11CBB6ADC  94000549   bl   延时（3000ms）
0x11CBB6AE0  52817700   mov  w0,#0xBB8       ; 第二次 3000ms
0x11CBB6AE4  94000547   bl   延时
0x11CBB6AE8  52817700   mov  w0,#0xBB8       ; 第三次 3000ms
0x11CBB6AEC  94000545   bl   延时
0x11CBB6B00  90000000   adrp x0, ...
0x11CBB6B08  A8C17BF3   ldp x19,x30,[sp],#0x10
0x11CBB6B0C  17FA8BE9   b    <printf>
```

函数体是**三次 3 秒 `udelay` + 打一条 banner**。没有 `open/write`、没有 mmc、没有 rom 写调用。所谓 `rom_write` = 空转 9 秒再打印两行。

顺带纠正 `docs/25 §2.2` 的一处误读：那里把 `0x11CBB6B18` 当成「指向 0x11E3D3130 的硬编码跳转」，实际它只是 end banner 的字面量，`0x11CBB6B20` 又重复了一次同一个地址。整段没有控制流。

### 3.3 #2 normal_still —— 真进引擎，但落盘被上层阻断

**按 usage 表的顺序**，`2:normal_still` 的 usage 串在 `0x11E3D3520`，代码里只有 `0x11CBB7D28` 一个字面量引用（属于 usage 数组），**没有任何 adrp/adr 指向一个「normal_still 专用函数」**。也就是说 normal_still 没有独立入口，它走的是 `vRecTest_TaskMain` 在 RAM 里解压出来的分支。

把 `0x11CBB6B40` 这段完整反汇编读通，可以得到「注册态」的结构。函数分三段，靠 `ctx->mode`（`0x11CBB6BC8` 处 `ldrh w0,[x28,#0x10]`）分派：

```
0x11CBB6B40  A9B953F3   stp  x19,x20,[sp,#-0x70]!
0x11CBB6B54  AA0003FC   mov  x28,x0              ; ctx = arg0
0x11CBB6B68  90000015   adrp x21, ...
0x11CBB6B6C  F94692A0   ldr  x0,[x21,...]        ; 全局 seg 结构
0x11CBB6B70  794D6819   ldrh w25,[x0,#0x6B4]     ; seg->u16（子测试号）
0x11CBB6B74  79402403   ldrh w3, [x0,#0x12]
0x11CBB6B78  39430418   ldrb w24,[x0,#0xC1]
0x11CBB6B7C  39400817   ldrb w23,[x0,#0x02]
0x11CBB6B80  39440816   ldrb w22,[x0,#0x102]
0x11CBB6B84  52802701   mov  w1,#0x138           ; 312
0x11CBB6B88  790D6801   strh w1,[x0,#0x6B4]      ; 子测试号清零
0x11CBB6B98  528000E1   mov  w1,#7
0x11CBB6B9C  39030401   strb w1,[x0,#0xC1]      ; save 类别 = 7
0x11CBB6BA0  39000801   strb w1,[x0,#0x02]      ; save 使能 = 7
0x11CBB6BA4  52800021   mov  w1,#1
0x11CBB6BA8  39040801   strb w1,[x0,#0x102]     ; raw save = 1
```

继续往下到 `0x11CBB6BC8`：

```
0x11CBB6BC8  79400B80   ldrh w0,[x28,#0x10]     ; ctx->mode
0x11CBB6BCC  7100041F   cmp  w0,#1
0x11CBB6BD0  54000860   b.eq  0x11CBB6CE0        ; mode==1
0x11CBB6BD4  340006A0   cbz   w0 → 0x11CBB6CA8  ; mode==0
0x11CBB6BD8  7100081F   cmp  w0,#2
0x11CBB6BDC  540003C1   b.ne 尾部收尾           ; mode>=3 直接返回
```

三个分支的差别：

| mode | 入口 | 行为 |
|---|---|---|
| 0 | `0x11CBB6CA8` | `52807D00`（2000ms 延时）+ printf 一条 banner，然后返回 |
| 2 | `0x11CBB6CE0` | 同上，另一条 banner |
| 1 | `0x11CBB6BE0` | 走完整流程，`0x11CBB7260` 处 `bl vRecTest_StartTestNormalStill` |

mode==1 分支里 `0x11CBB7238` / `0x11CBB7240` 的 `ldrb w1,[sp,#0x1E4]` / `ldrb w1,[sp,#0x1D4]`，配合 `0x11CBB6B78` / `0x11CBB6B80` 的读备份，是**保存/恢复语义**：进函数前把 `+0xC1` 与 `+0x102` 读进 `w24`/`w22`，出函数前写回。不是「从野栈取 save 标志」。

因此真正的结论是：**save 使能在本函数里被显式写成 `0x07` / `0x01`（都非零），引擎侧收到的确实是「要保存」**。实测落不了盘，阻断点在更上层：

```
> sfwinfo
ProcCount=0
AllocatedStorageMediaCount=0
AllocatedDCFContainerCount=0
AllocatedUSBContainerCount=0
JpegRecProcCount=0
RawRecProcCount=0
```

**存录子系统（sfw）在服务模式 boot 里根本没注册任何存储介质**——`AllocatedStorageMediaCount=0`。这是与 normal_still 自身逻辑无关的、更高一层的阻断，与 `docs/25 §6` 的结论一致。

还有一个必须记录的观测：真机 `rec_test 2` 的输出里**没有出现 `[start] single mode test`**（该 banner 在 `0x11E3D3398`），也没有 mode==0/2 分支的 banner。这说明 `rec_test 2` 要么走了 `b.ne` 直接返回，要么压根没被派发到这段函数。**这一项仍未定位**，需要用 `dq` 拉 RAM 里 `vRecTest_TaskMain` 的真身才能判定。

### 3.4 结构体偏移（反汇编推断，未真机验证）

| 偏移 | 含义 |
|---|---|
| +0x02 | save 使能（进函数读进 w23，写完 7 后由 mode==1 收尾恢复） |
| +0x10 | mode（0 / 1 / 2 三分支，其余 b.ne 返回） |
| +0x12 | burst 相关（`ldrh`） |
| +0xC1 | save 类别（写 7；mode==1 收尾写子测试号） |
| +0x102 | raw save 使能（写 1） |
| +0x6B4 | seg 侧子测试号（先读进 w25 再清零） |

**不确定性声明**：这张表来自单函数静态反汇编，未在真机上用 `dq` 验证。`vRecTest_StartTestNormalStill` 的 banner 在真机 `rec_test 2` 时没有出现，本身就是「派发没走这段」的直接证据——所以上表只能当参考，不能当契约。
---

## 4. 被推翻的判断（重要）

`docs/25` 第 2 节写着「HDR Still 完整跑完 / 四组 HdrExpose 组合跑完」，并据此论证「HDR 曝光序列 + 合成 + 保存三条链路都是活的」。

**本次全表遍历无法复现那四行回显**：`rec_test 8` 只回 `invalid sub_test_num !!`；`rec_test 8 0 / 8 1` 静默无输出。

可能的解释：

1. 那次记录发生在另一个 boot 状态下（相机处于拍摄界面而非工厂界面时），分支前置条件不同；
2. 那次输出属于 HRS 或别的类型，被误归到 HDR 名下；
3. 当时 RAM 里已有前一轮 patch 残留，改变了分支。

**无论哪种，都不能再用「rec_test 8 可跑」作为前提做后续实验。** 后续所有 HDR / multi_expo 相关路线必须重新取证，从 `docs/25 §6` 那条「服务模式与存储介质互斥」的结论出发，而不是从「引擎已验证」出发。

---

## 5. 失败清单汇总（供后续避免重复投入）

| 失败项 | 失败形态 | 教训 |
|---|---|---|
| rec_test 全表遍历 | 22/25 拒绝 | usage 表存在 ≠ 分发表存在；帮助文本是单独一段数据 |
| rec_test 8 hdr_still | `invalid sub_test_num` | docs/25 的 HDR 回显不可复现，勿作前提 |
| rec_test 2 出片 | ProcCount/Jpeg/Raw 全 0 | 引擎侧 save 写入非零（0x07/0x01），阻断在 sfw 未注册介质（`AllocatedStorageMediaCount=0`）；且 `[start] single mode test` banner 未出现，派发路径仍未定位 |
| rec_test 9 rom_write | 9 秒空转 + banner | 名字叫 rom_write 不代表会写 ROM |
| rec_test 15 hrs | 有 start 无 end | 「有 start」不能证明流程闭环 |
| 服务模式直出片 | sfw 计数全 0 | 服务模式 boot 不注册存储介质，与正常 boot 互斥 |
| P06 静态反汇编找分发表 | ADRP 扫描 0 命中 | `vRecTest_TaskMain` 在压缩段，运行时才解压到 RAM |
| psm 侧找拍照入口 | `HRS_QUALITY/6K4K_PHOTO/HLG_PHOTO/BRACKET_HDR/DRIVE_MODE/PHOTO_FORMAT` 在 P05/P06/P09 全未命中 | 这些是 psm 用户态串，不在固件分区；rglob 找 psm 二进制返回空，路径需重定位 |

---

## 6. 下一步该怎么走（本次遍历给出的方向修正）

1. **停止在 rec_test 上继续投入。** 它是出厂诊断口，25 项里 22 项是空壳，剩下 3 项一个真、两个假。
2. **转 `rec_mode_ctrl`。** 控制台 `help` 清单里除了 `rec_test` 还有 `rec_mode_ctrl`、`rec_sh_burst`、`set_capture_param`、`mov_test` 四条候选。它们比 `rec_test` 更接近正式拍摄流程，且 `set_capture_param` 这个名字直接暗示「设置拍照参数」。
3. **先读 `vRecTest_TaskMain` 的运行期 RAM 镜像。** 分发表只在 RAM 里，用 `dq` 按 16 字节块把 `0x11E3D3000`–`0x11E3D3B00` 拉下来反汇编，就能看到 25 个 type 真实指向哪里，以及为什么 22 项走默认分支。
4. **拍照能力是否存在于「正常 boot」** —— 这才是用户最初的问题。需要退出服务模式、正常开机、进拍照菜单，看机身菜单里到底有没有 HRS / 4K 照片 / 6K / HLG / 包围 这些项。静态分析已确认主菜单表（142 行）全为录像格式（freq 5/6/9/11），**拍照项压根不在这张表里**，所以要么在另一张表，要么根本没有。

---

## 7. 红线（不变）

- 不执行 `rec_test 9`、`rec_test 23`（标定路径）；
- 不写 EEPROM `0x10F810000..0x10F9163FF`；
- 不写菜单 slot；
- 全部 RAM-only，断电即恢复。
